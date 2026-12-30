# Trending Dashboard

Pick a category, then a sub-category, and see what is trending right now. It runs on your own computer and opens in your browser. It needs only Python 3.8 or newer: no accounts, API keys or packages.

![The Tennis page of the dashboard](docs/screenshot.png)

## Run it

```
git clone https://github.com/rameshbabu-tech-fun/trending-dashboard.git
cd trending-dashboard
python3 app.py
```

Press Control+C in Terminal to stop it.

## What it shows

- **Now**: what people in the US are searching for. Click one to see its news.
- **Categories**: News, Sports, Entertainment, Education, Technology, Business, Health and Science, each with sub-categories.
- **Any topic**: type anything in the box at the top.
- **Discussions**: the most upvoted Hacker News posts of the week, for some Technology sub-categories.

## How "trending" is decided

Articles with similar headlines are grouped into one story. A story ranks higher when more outlets cover it and when it is newer. The grouping compares words, so now and then it joins two different stories or misses a match.

## Add your own sub-category

Add a line to `categories.json` and restart the app:

```
{"id": "golf", "name": "Golf", "query": "golf PGA"}
```

`query` is a Google News search. Add `"days": 7` for quiet topics (the default is 2 days), or `"hn": "word"` for Hacker News posts.

## Where the data comes from

Public feeds from Google News and Google Trends, and the Hacker News search API. Only your topic goes to them. Results are kept for 5 minutes. Many quick clicks can make Google News refuse for a few minutes. These feeds are for personal use, so check their terms before putting this on a public website.

## Files

| File | What it does |
|---|---|
| `categories.json` | Categories and sub-categories |
| `sources.py` | Fetches the feeds, groups and ranks the stories |
| `app.py` | Small web server that only this computer can reach |
| `ui/` | The page: HTML, CSS and plain JavaScript |
| `tests/` | Run with `python3 -m unittest discover tests` |

## License

[MIT](LICENSE)
