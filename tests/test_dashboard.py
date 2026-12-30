import json
import ssl
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app  # noqa: E402
import sources  # noqa: E402


def item(title, source, date="Wed, 30 Dec 2026 10:00:00 GMT", link="https://example.com/a", desc=""):
    return (f"<item><title>{title} - {source}</title><link>{link}</link><pubDate>{date}</pubDate>"
            f"<description>{desc}</description><source url='https://example.com'>{source}</source></item>")


def feed(*items):
    return ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()


NOW = sources.when("Wed, 30 Dec 2026 12:00:00 GMT")


class Ranking(unittest.TestCase):
    def test_same_story_is_grouped_and_ranks_first(self):
        articles = sources.parse_news(feed(
            item("Local club opens new courts", "Paper A"),
            item("Rivera wins Brisbane final in three sets", "Paper B"),
            item("Rivera beats Olsen to win Brisbane final", "Paper C"),
        ))
        top = sources.rank_stories(articles, "tennis", NOW)
        self.assertEqual(2, len(top))
        self.assertEqual("Rivera wins Brisbane final in three sets", top[0]["title"])
        self.assertEqual(2, top[0]["outlets"])
        self.assertEqual("Paper C", top[0]["coverage"][0]["source"])

    def test_fresh_beats_old(self):
        articles = sources.parse_news(feed(
            item("Alpha story", "A", "Mon, 28 Dec 2026 10:00:00 GMT"), item("Beta story", "B")))
        self.assertEqual("Beta story", sources.rank_stories(articles, "", NOW)[0]["title"])

    def test_related_coverage_counts(self):
        desc = ('&lt;ol&gt;&lt;li&gt;&lt;a href="https://x.com/1" target="_blank"&gt;Other take&lt;/a&gt;&amp;nbsp;'
                '&amp;nbsp;&lt;font color="#6f6f6f"&gt;Paper Z&lt;/font&gt;&lt;/li&gt;&lt;/ol&gt;')
        story = sources.rank_stories(sources.parse_news(feed(item("Big story", "A", desc=desc))), "", NOW)[0]
        self.assertEqual(2, story["outlets"])

    def test_unsafe_links_and_entities_are_refused(self):
        self.assertEqual([], sources.parse_news(feed(item("Bad", "A", link="javascript:alert(1)"))))
        with self.assertRaises(sources.SourceError):
            sources.parse_xml(b'<!DOCTYPE x [<!ENTITY a "b">]><x/>')

    def test_searches_sorted_by_traffic(self):
        body = (b'<rss xmlns:ht="https://trends.google.com/trending/rss"><channel>'
                b"<item><title>small</title><ht:approx_traffic>200+</ht:approx_traffic></item>"
                b"<item><title>big</title><ht:approx_traffic>50,000+</ht:approx_traffic></item></channel></rss>")
        self.assertEqual(["big", "small"], [s["title"] for s in sources.parse_searches(body)])


class Certificates(unittest.TestCase):
    def test_mac_uses_its_own_list_and_still_checks(self):
        empty = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # like a Mac Python with no certificates
        with patch.object(sources.sys, "platform", "darwin"), \
                patch.object(sources.ssl, "create_default_context", return_value=empty), \
                patch.object(empty.__class__, "load_verify_locations") as load, \
                patch.object(sources.subprocess, "run") as run:
            run.return_value.stdout = b"PEM"
            context = sources.trusted_certificates()
        self.assertEqual([{"cafile": "/etc/ssl/cert.pem"}, {"cadata": "PEM"}], [c[1] for c in load.call_args_list])
        self.assertTrue(context.check_hostname)
        self.assertEqual(ssl.CERT_REQUIRED, context.verify_mode)


class Server(unittest.TestCase):
    def setUp(self):
        self.server = app.make_server(0)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def get(self, path, **headers):
        try:
            with urlopen(Request(self.base + path, headers=headers)) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_every_category_loads_and_is_cached(self):
        def fake(url):
            if "news.google.com" not in url:
                raise sources.SourceError("refused")
            return feed(item("Hello", "A"))
        with patch.object(sources, "fetch", side_effect=fake) as fetch:
            for c in self.get("/api/menu")[1]:
                for s in [""] + [s["id"] for s in c["subs"]]:
                    code, data = self.get(f"/api/trending?category={c['id']}&sub={s}")
                    self.assertEqual((200, 1, []), (code, len(data["stories"]), data["discussions"]))
            calls = fetch.call_count
            self.get("/api/trending?category=sports&sub=tennis")
            self.assertEqual(calls, fetch.call_count)

    def test_errors(self):
        self.assertEqual(502, self.get("/api/trending?category=nope")[0])
        self.assertEqual(404, self.get("/../app.py")[0])
        self.assertEqual(403, self.get("/api/menu", Host="evil.example")[0])


if __name__ == "__main__":
    unittest.main()
