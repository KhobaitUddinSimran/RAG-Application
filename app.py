"""Run Dataset Scout on the local loopback interface."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import urlsplit

import discovery
import llm
from selector import CATALOG, OPTIONS, search, validate_request


STATIC = Path(__file__).parent / "static"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/favicon.ico": ("", ""),
}


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, payload):
        self.respond(status, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8"))

    def trusted_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"localhost:{port}", f"127.0.0.1:{port}"}

    def do_GET(self):
        if not self.trusted_host():
            return self.send_json(403, {"error": "Open the app using its local URL."})
        path = urlsplit(self.path).path
        if path == "/api/catalog":
            return self.send_json(200, {"count": len(CATALOG), "options": OPTIONS,
                                        "datasets": CATALOG, "ai_available": llm.configured()})
        if path not in ASSETS:
            return self.send_json(404, {"error": "Page not found."})
        name, content_type = ASSETS[path]
        self.respond(200 if name else 204, content_type or "text/plain",
                     (STATIC / name).read_bytes() if name else b"")

    def do_POST(self):
        if not self.trusted_host():
            return self.send_json(403, {"error": "Open the app using its local URL."})
        path = urlsplit(self.path).path
        if path not in ("/api/search", "/api/requirements"):
            return self.send_json(404, {"error": "Page not found."})
        origin = self.headers.get("Origin")
        if origin is not None and origin != f'http://{self.headers["Host"]}':
            return self.send_json(403, {"error": "Search requests must come from the app."})
        if self.headers.get_content_type() != "application/json":
            return self.send_json(415, {"error": "Send the search as JSON."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if not 0 < length <= 16384:
            return self.send_json(400, {"error": "Send a JSON search under 16 KB."})
        try:
            payload = json.loads(self.rfile.read(length))
            brief, filters, use_ai = validate_request(payload)
            if path == "/api/requirements":
                if not brief:
                    return self.send_json(400, {"error": "Add a project brief first."})
                if not llm.configured():
                    return self.send_json(503, {"error": "Requirement suggestions need a Groq API key."})
                suggestions = llm.suggest_requirements(brief)
                if suggestions is None:
                    return self.send_json(503, {"error": "Suggestions are unavailable. You can enter requirements manually."})
                return self.send_json(200, {"requirements": suggestions})
            requirements = llm.clean_requirements(payload.get("requirements", []))
            mode = payload.get("mode", "catalog")
            if mode not in ("catalog", "online"):
                raise ValueError("Choose catalog or online search.")
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            return self.send_json(400, {"error": "The search could not be read as JSON."})
        except ValueError as error:
            return self.send_json(400, {"error": str(error)})

        results = search(brief, filters)
        sources = [{"name": "Local catalog", "status": "ok", "found": len(results)}]
        if mode == "online":
            online, online_sources = discovery.search_online(brief, filters)
            results = online + results
            sources.extend(online_sources)
            fit_order = {"match": 0, "candidate": 1, "unknown": 2, "miss": 3}
            results.sort(key=lambda item: fit_order[item["fit"]])
        warning = None
        reviews = {}
        if use_ai and not llm.configured():
            warning = "AI review needs a Groq API key. Showing search results."
        elif use_ai and not brief:
            warning = "Add a project brief to use AI review."
        elif use_ai and results:
            reviewable = [item for item in results if item["evidence"]][:6]
            reviews = llm.review(brief, reviewable, requirements) if reviewable else {}
            if not reviews:
                warning = "AI review was unavailable. Showing search results."
            elif len(reviews) < len(results):
                warning = "AI review was only available for some results."
        for item in results:
            item["review"] = reviews.get(item["id"], [])
        self.send_json(200, {"results": results, "warning": warning, "sources": sources})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as http:
        print(f"Dataset Scout · http://127.0.0.1:{http.server_port}", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
