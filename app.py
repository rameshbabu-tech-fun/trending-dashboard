"""Trending Dashboard: a small local web server. Run: python3 app.py"""
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from sources import Dashboard, SourceError

HERE = Path(__file__).resolve().parent
PORT = 8770
PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    dashboard: Dashboard

    def log_message(self, *args: Any) -> None:
        pass

    def _send(self, code: int, body: bytes, kind: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: Any, code: int = 200) -> None:
        self._send(code, json.dumps(data).encode(), "application/json")

    def do_GET(self) -> None:
        # Refuses other websites that point their own domain name at this computer.
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self._json({"error": "Not allowed"}, 403)
        url = urlparse(self.path)
        if url.path in PAGES:
            name, kind = PAGES[url.path]
            return self._send(200, (HERE / "ui" / name).read_bytes(), kind)

        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        fresh = query.get("fresh") == "1"
        try:
            if url.path == "/api/menu":
                self._json(self.dashboard.menu())
            elif url.path == "/api/searches":
                self._json(self.dashboard.searches(fresh))
            elif url.path == "/api/trending":
                self._json(self.dashboard.trending(query.get("category", ""), query.get("sub", ""), fresh))
            elif url.path == "/api/topic":
                self._json(self.dashboard.topic(query.get("q", ""), fresh))
            else:
                self._json({"error": "Not found"}, 404)
        except SourceError as e:
            self._json({"error": str(e)}, 502)


def make_server(port: int) -> ThreadingHTTPServer:
    categories = json.loads((HERE / "categories.json").read_text("utf-8"))
    handler = type("BoundHandler", (Handler,), {"dashboard": Dashboard(categories)})
    # 127.0.0.1 means only this computer can reach the app.
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main() -> None:
    try:
        server = make_server(PORT)
    except OSError:
        server = make_server(0)  # the usual port is busy, so take any free one
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Trending Dashboard is running at {url}\nPress Control+C here to stop it.")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
