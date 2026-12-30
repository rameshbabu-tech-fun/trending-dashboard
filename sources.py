"""Fetches public feeds and works out what is trending. Standard library only."""
import html
import json
import re
import ssl
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

NEWS = "https://news.google.com/rss"
TRENDS = "https://trends.google.com/trending/rss?geo=US"
REGION = "hl=en-US&gl=US&ceid=US:en"
MAC_CERTIFICATES = "/etc/ssl/cert.pem"
MAC_KEYCHAIN = "/System/Library/Keychains/SystemRootCertificates.keychain"
MAX_BYTES = 5_000_000
CACHE_SECONDS = 300
MAX_CACHED = 200
NOT_NEWS = {"Facebook", "Instagram", "YouTube", "TikTok"}
STOP = set(
    "a an and are as at be but by for from has have he her his how in into is it its new not of on or "
    "over says she that the their they this to up vs was what when where who why will with after about".split()
)


class SourceError(Exception):
    """A message that is safe to show on the page."""


def trusted_certificates() -> ssl.SSLContext:
    """Checks websites as usual. On a Mac it also uses the Mac's own list of trusted
    certificate authorities, because Python there often comes without one."""
    context = ssl.create_default_context()
    if sys.platform == "darwin":
        try:
            context.load_verify_locations(cafile=MAC_CERTIFICATES)
        except (OSError, ssl.SSLError):
            pass
        try:
            found = subprocess.run(["/usr/bin/security", "find-certificate", "-a", "-p", MAC_KEYCHAIN],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=True)
            context.load_verify_locations(cadata=found.stdout.decode("ascii"))
        except (OSError, ValueError, ssl.SSLError, subprocess.SubprocessError):
            pass
    return context


_context: Optional[ssl.SSLContext] = None
_context_lock = threading.Lock()


def certificates() -> ssl.SSLContext:
    global _context
    with _context_lock:
        if _context is None:
            _context = trusted_certificates()
        return _context


def fetch(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "TrendingDashboard/1.0 (personal feed reader)"})
    try:
        with urlopen(request, timeout=12, context=certificates()) as response:
            body = response.read(MAX_BYTES + 1)
    except HTTPError as e:
        raise SourceError(f"{urlparse(url).netloc} answered with error {e.code}. Try again in a few minutes.")
    except URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            raise SourceError(
                f"The security certificate of {urlparse(url).netloc} could not be verified, so nothing was "
                "loaded. Check that your computer's date and time are right. A VPN, antivirus or work "
                "network that inspects traffic can also cause this."
            )
        raise SourceError(f"Can't reach {urlparse(url).netloc}. Check your internet connection.")
    except OSError:
        raise SourceError(f"{urlparse(url).netloc} took too long to answer. Try again.")
    if len(body) > MAX_BYTES:
        raise SourceError("The feed was larger than expected.")
    return body


def parse_xml(body: bytes) -> ET.Element:
    if b"<!ENTITY" in body or b"<!DOCTYPE" in body:
        raise SourceError("The feed was not in the expected format.")
    try:
        return ET.fromstring(body)
    except ET.ParseError:
        raise SourceError("The feed was not in the expected format.")


def when(text: Optional[str]) -> float:
    try:
        return parsedate_to_datetime(text or "").timestamp()
    except (TypeError, ValueError, IndexError):
        return 0.0


def web_link(url: Optional[str]) -> str:
    return url if url and urlparse(url).scheme in ("http", "https") else ""


# ---- News stories ----

def news_url(place: Dict[str, Any]) -> str:
    if place.get("topic") == "TOP":
        return f"{NEWS}?{REGION}"
    if "topic" in place:
        return f"{NEWS}/headlines/section/topic/{place['topic']}?{REGION}"
    query = f"{place['query']} when:{place.get('days', 2)}d"
    return f"{NEWS}/search?q={quote(query)}&{REGION}"


def parse_news(body: bytes) -> List[Dict[str, Any]]:
    articles = []
    for item in parse_xml(body).iter("item"):
        source = (item.findtext("source") or "").strip()
        title = " ".join((item.findtext("title") or "").split())
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        link = web_link(item.findtext("link"))
        if not title or not link or source in NOT_NEWS:
            continue
        # Section feeds list other outlets' coverage of the same story in the description.
        related = [
            {"title": html.unescape(t), "link": web_link(html.unescape(u)), "source": html.unescape(s)}
            for u, t, s in re.findall(
                r'<a href="([^"]+)"[^>]*>([^<]*)</a>(?:&nbsp;|\s)*<font[^>]*>([^<]*)</font>',
                item.findtext("description") or "",
            )
        ]
        articles.append({
            "title": title, "link": link, "source": source, "time": when(item.findtext("pubDate")),
            "related": [r for r in related if r["link"]],
        })
    return articles


def words(title: str, ignore: Set[str]) -> Set[str]:
    found = re.findall(r"\w+", re.sub(r"['’]s?\b", "", title.lower()))
    return {w for w in found if len(w) > 1 and w not in STOP and w not in ignore}


def same_story(a: Set[str], b: Set[str]) -> bool:
    shared = len(a & b)
    return shared >= 3 and shared / min(len(a), len(b)) >= 0.45


def rank_stories(articles: List[Dict[str, Any]], query: str = "", now: Optional[float] = None,
                 limit: int = 20) -> List[Dict[str, Any]]:
    """Groups articles about one story. More outlets and fresher coverage rank higher."""
    now = time.time() if now is None else now
    ignore = words(query, set())
    groups: List[Tuple[Set[str], List[Dict[str, Any]]]] = []
    for article in articles:
        key = words(article["title"], ignore)
        for lead, members in groups:
            if same_story(lead, key):
                members.append(article)
                break
        else:
            groups.append((key, [article]))

    stories = []
    for _, members in groups:
        lead = members[0]
        coverage: Dict[str, Dict[str, str]] = {}
        for m in members:
            for c in [m] + m["related"]:
                if c["source"]:
                    coverage.setdefault(c["source"], {k: c[k] for k in ("title", "link", "source")})
        newest = max(m["time"] for m in members)
        age_hours = max(0.0, (now - newest) / 3600) if newest else 48.0
        outlets = max(1, len(coverage))
        stories.append({
            "title": lead["title"], "link": lead["link"], "source": lead["source"], "time": newest,
            "outlets": outlets,
            "coverage": [c for s, c in coverage.items() if s != lead["source"]][:8],
            "score": outlets / (1 + age_hours / 12),
        })
    stories.sort(key=lambda s: -s["score"])
    return stories[:limit]


# ---- Discussions ----

def hacker_news_posts(query: str) -> List[Dict[str, Any]]:
    week_ago = int(time.time()) - 7 * 86400
    params = urlencode({"query": query, "tags": "story", "hitsPerPage": 30,
                        "restrictSearchableAttributes": "title", "typoTolerance": "false",
                        "numericFilters": f"created_at_i>{week_ago}"})
    try:
        hits = json.loads(fetch("https://hn.algolia.com/api/v1/search?" + params))["hits"]
        # The search also matches the start of words ("AI" finds "airstrikes"), so check whole words.
        whole = re.compile(rf"\b{re.escape(query)}s?\b", re.I)
        hits = [h for h in hits if whole.search(h.get("title") or "")]
        hits.sort(key=lambda h: -(h.get("points") or 0))
        return [{
            "title": h["title"], "link": f"https://news.ycombinator.com/item?id={int(h['objectID'])}",
            "note": f"Hacker News, {h.get('points') or 0} points, {h.get('num_comments') or 0} comments",
        } for h in hits[:8] if h.get("title")]
    except (ValueError, KeyError, TypeError):
        raise SourceError("Hacker News answered in an unexpected format.")


# ---- Trending searches ----

def parse_searches(body: bytes) -> List[Dict[str, Any]]:
    ns = "{https://trends.google.com/trending/rss}"
    out = []
    for item in parse_xml(body).iter("item"):
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        news = item.find(ns + "news_item")
        story = None
        if news is not None and web_link(news.findtext(ns + "news_item_url")):
            story = {
                "title": html.unescape(news.findtext(ns + "news_item_title") or ""),
                "link": news.findtext(ns + "news_item_url"),
                "source": news.findtext(ns + "news_item_source") or "",
            }
        traffic = (item.findtext(ns + "approx_traffic") or "").strip()
        out.append({"title": title, "traffic": traffic, "time": when(item.findtext("pubDate")), "story": story})
    out.sort(key=lambda s: -int(re.sub(r"\D", "", s["traffic"]) or 0))
    return out


# ---- What the page asks for ----

class Dashboard:
    def __init__(self, categories: List[Dict[str, Any]]) -> None:
        self.categories = categories
        self._cache: Dict[str, Tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def _cached(self, key: str, fresh: bool, load: Callable[[], Any]) -> Any:
        with self._lock:
            hit = self._cache.get(key)
        # Even a refresh waits 20 seconds, so repeated clicks don't flood the feeds.
        if hit and time.time() - hit[0] < (20 if fresh else CACHE_SECONDS):
            return hit[1]
        value = load()
        with self._lock:
            if len(self._cache) >= MAX_CACHED:
                self._cache.pop(min(self._cache, key=lambda k: self._cache[k][0]))
            self._cache[key] = (time.time(), value)
        return value

    def menu(self) -> List[Dict[str, Any]]:
        return [{"id": c["id"], "name": c["name"], "subs": [{"id": s["id"], "name": s["name"]} for s in c["subs"]]}
                for c in self.categories]

    def searches(self, fresh: bool = False) -> Dict[str, Any]:
        return self._cached("searches", fresh, lambda: {
            "updated": time.time(), "searches": parse_searches(fetch(TRENDS))})

    def trending(self, category: str, sub: str = "", fresh: bool = False) -> Dict[str, Any]:
        place = next((c for c in self.categories if c["id"] == category), None)
        if place and sub:
            place = next((s for s in place["subs"] if s["id"] == sub), None)
        if not place:
            raise SourceError("That category doesn't exist.")
        return self._cached(f"place:{category}/{sub}", fresh, lambda: self._load(place))

    def topic(self, text: str, fresh: bool = False) -> Dict[str, Any]:
        text = " ".join(text.split())[:80]
        if not text:
            raise SourceError("Type a topic first.")
        return self._cached("topic:" + text.lower(), fresh, lambda: self._load({"query": text}))

    @staticmethod
    def _load(place: Dict[str, Any]) -> Dict[str, Any]:
        def talk() -> List[Dict[str, Any]]:
            # Discussions are an extra: when the site refuses, the news still shows.
            try:
                if "hn" in place:
                    return hacker_news_posts(place["hn"])
            except SourceError:
                pass
            return []

        with ThreadPoolExecutor(1) as pool:
            discussions = pool.submit(talk)
            articles = parse_news(fetch(news_url(place)))
            return {"updated": time.time(), "stories": rank_stories(articles, place.get("query", "")),
                    "discussions": discussions.result()}
