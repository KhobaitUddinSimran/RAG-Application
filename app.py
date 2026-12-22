"""Run Dataset Scout on the local loopback interface."""
import argparse
from contextlib import closing
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit

import discovery
import llm
from recommendation import recommend, topic_reason
from selector import CATALOG, OPTIONS, search, validate_request


STATIC = Path(__file__).parent / "static"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/quality.js": ("quality.js", "text/javascript; charset=utf-8"),
    "/favicon.ico": ("", ""),
}
ONLINE_SEARCH_SLOTS = BoundedSemaphore(3)
QUICK_SOURCES = ("Hugging Face", "Zenodo", "DataCite")


def review_results(brief, filters, use_ai, requirements, results, sources):
    warning = None
    reviews = {}
    if use_ai and not llm.configured():
        warning = "AI review needs a Gemini API key. Showing search results."
    elif use_ai and not brief:
        warning = "Add a project brief to use AI review."
    elif use_ai and results:
        reviewable = [item for item in results if item["evidence"]][:6]
        reviews = llm.review(brief, reviewable, requirements) if reviewable else {}
        if not reviews:
            warning = "AI review was unavailable. Showing search results."
        elif len(reviews) < len(results):
            warning = "AI review was only available for some results."
    reviewed = [{**item, "review": reviews.get(item["id"], []),
                 "weak_topic_match": bool(brief and not item.get("discovery_lead") and topic_reason(item, brief) is None)}
                for item in results]
    return {"results": reviewed, "warning": warning, "sources": sources,
            "recommendation": recommend(brief, filters, requirements, reviewed)}


def progressive_search(brief, filters, use_ai, requirements, providers, search_topic="",
                       ai_search=False, depth="quick"):
    online_topic = discovery.canonical_topic(search_topic or brief)
    exact_doi = discovery.normalize_doi(online_topic)
    exact_zenodo = discovery.zenodo_record_id(online_topic)
    exact_dataverse = discovery.dataverse_record_doi(search_topic or brief)
    if exact_dataverse and "Harvard Dataverse" in providers:
        providers = {"Harvard Dataverse": providers["Harvard Dataverse"]}
    elif exact_doi and "DataCite" in providers:
        providers = {"DataCite": providers["DataCite"]}
    elif exact_zenodo and "Zenodo" in providers:
        providers = {"Zenodo": providers["Zenodo"]}
    elif "/" in online_topic and discovery.REPO_ID.fullmatch(online_topic) and "Hugging Face" in providers:
        providers = {"Hugging Face": providers["Hugging Face"]}
    local = search(brief, filters)
    local_source = {"name": "Local catalog", "status": "ok", "found": len(local)}
    sources = {name: {"name": name, "status": "searching", "found": 0} for name in providers}
    completed = {}
    ranked = local
    coverage = [local_source, *sources.values()]
    yield {"stage": "searching", "sources": coverage, "results": ranked}
    topics = [online_topic]
    plan_status = "manual" if search_topic else "literal"
    exact = exact_doi or exact_zenodo or ("/" in online_topic and discovery.REPO_ID.fullmatch(online_topic))
    if ai_search and brief and not search_topic and not exact:
        if llm.configured():
            yield {"stage": "planning", "sources": coverage, "results": ranked}
            suggestions = llm.suggest_topics(brief)
            if suggestions:
                topics = suggestions + [brief]
                plan_status = "expanded"
            else:
                plan_status = "fallback"
        else:
            plan_status = "fallback"
    search_plan = {"status": plan_status, "topics": topics, "depth": depth}
    with closing(discovery.provider_results(topics[0], filters, providers,
                                            alternatives=topics[1:], deep=depth == "deep")) as updates:
        for name, (items, status) in updates:
            completed[name] = items
            sources[name] = status
            # Merging attaches evidence to the first record. Keep provider outputs pristine.
            candidates = [item for provider in providers for item in completed.get(provider, [])]
            online = discovery.merge_duplicates(deepcopy(candidates), filters)
            ranked = discovery.rank_shortlist(online + local, online_topic, alternatives=topics[0:2])
            coverage = [local_source, *sources.values()]
            yield {"stage": "searching", "sources": coverage, "results": ranked}
    if plan_status == "expanded":
        yield {"stage": "reranking", "sources": coverage, "results": ranked}
        ranked = llm.semantic_rerank(brief, ranked)
        search_plan["semantic_rerank"] = "applied" if any(
            item.get("semantic_relevance") for item in ranked
        ) else "not_applied"
    if use_ai and brief and llm.configured() and any(item["evidence"] for item in ranked):
        yield {"stage": "reviewing", "sources": coverage, "results": ranked}
    final = review_results(brief, filters, use_ai, requirements, ranked, coverage)
    if plan_status == "fallback":
        final["warning"] = "AI search planning unavailable; used the original brief. " + (final["warning"] or "")
    elif search_plan.get("semantic_rerank") == "not_applied" and len(ranked) > 1:
        final["warning"] = "AI topical reranking was not applied; showing deterministic ranking. " + (final["warning"] or "")
    yield {"stage": "complete", "search_plan": search_plan, **final}


class Handler(BaseHTTPRequestHandler):
    def start_response(self, status, content_type, length=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if length is None:
            self.send_header("Connection", "close")
            self.close_connection = True
        else:
            self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()

    def respond(self, status, content_type, body):
        self.start_response(status, content_type, len(body))
        self.wfile.write(body)

    def send_json(self, status, payload):
        self.respond(status, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8"))

    def trusted_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"localhost:{port}", f"127.0.0.1:{port}"}

    def request_origin(self):
        return f'http://{self.headers["Host"]}'

    def request_path(self):
        return urlsplit(self.path).path

    def do_GET(self):
        if not self.trusted_host():
            return self.send_json(403, {"error": "Open the app using its local URL."})
        path = self.request_path()
        if path == "/api/catalog":
            return self.send_json(200, {"count": len(CATALOG), "options": OPTIONS,
                                        "datasets": CATALOG, "ai_available": llm.configured(),
                                        "online_sources": list(discovery.online_providers()),
                                        "quick_sources": QUICK_SOURCES})
        if path not in ASSETS:
            return self.send_json(404, {"error": "Page not found."})
        name, content_type = ASSETS[path]
        self.respond(200 if name else 204, content_type or "text/plain",
                     (STATIC / name).read_bytes() if name else b"")

    def do_POST(self):
        if not self.trusted_host():
            return self.send_json(403, {"error": "Open the app using its local URL."})
        path = self.request_path()
        if path not in ("/api/search", "/api/search/stream", "/api/requirements", "/api/file-check"):
            return self.send_json(404, {"error": "Page not found."})
        origin = self.headers.get("Origin")
        if origin is not None and origin != self.request_origin():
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
            if path == "/api/file-check":
                if not isinstance(payload, dict):
                    raise ValueError("Choose a supported publisher file.")
                if not ONLINE_SEARCH_SLOTS.acquire(blocking=False):
                    return self.send_json(429, {"error": "Online search is busy. Try again shortly."})
                try:
                    result = discovery.check_publisher_file(payload.get("record_url"), payload.get("version"),
                                                            payload.get("filename"))
                    return self.send_json(200, result)
                finally:
                    ONLINE_SEARCH_SLOTS.release()
            brief, filters, use_ai = validate_request(payload)
            if path == "/api/requirements":
                if not brief:
                    return self.send_json(400, {"error": "Add a project brief first."})
                if not llm.configured():
                    return self.send_json(503, {"error": "Requirement suggestions need a Gemini API key."})
                suggestions = llm.suggest_requirements(brief)
                if suggestions is None:
                    return self.send_json(503, {"error": "Suggestions are unavailable. You can enter requirements manually."})
                return self.send_json(200, {"requirements": suggestions})
            requirements = llm.clean_requirements(payload.get("requirements", []))
            mode = payload.get("mode", "catalog")
            if mode not in ("catalog", "online"):
                raise ValueError("Choose catalog or online search.")
            if path == "/api/search/stream" and mode != "online":
                raise ValueError("Progressive search is available in online mode.")
            search_topic = payload.get("search_topic", "") if mode == "online" else ""
            if not isinstance(search_topic, str) or len(search_topic) > 160:
                raise ValueError("Keep online search terms within 160 characters.")
            search_topic = search_topic.strip()
            ai_search = payload.get("ai_search", False)
            depth = payload.get("depth", "quick")
            if type(ai_search) is not bool or depth not in ("quick", "deep"):
                raise ValueError("Choose Quick or Deep Search and a valid AI planning setting.")
            providers = discovery.online_providers()
            if mode == "online" and "sources" in payload:
                names = payload["sources"]
                if not isinstance(names, list) or not names or len(names) > len(providers) or any(
                    not isinstance(name, str) or name not in providers for name in names
                ):
                    raise ValueError("Select at least one listed online source.")
                providers = {name: provider for name, provider in providers.items() if name in names}
            elif mode == "online" and "depth" in payload and depth == "quick":
                providers = {name: provider for name, provider in providers.items() if name in QUICK_SOURCES}
            elif mode == "online":
                providers.pop("Web search", None)
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            return self.send_json(400, {"error": "The search could not be read as JSON."})
        except ValueError as error:
            return self.send_json(400, {"error": str(error)})

        if mode == "online":
            if not ONLINE_SEARCH_SLOTS.acquire(blocking=False):
                return self.send_json(429, {"error": "Online search is busy. Try again shortly."})
            try:
                with closing(progressive_search(brief, filters, use_ai, requirements, providers,
                                                search_topic, ai_search, depth)) as updates:
                    if path == "/api/search/stream":
                        self.start_response(200, "application/x-ndjson; charset=utf-8")
                        for update in updates:
                            self.wfile.write(json.dumps(update).encode("utf-8") + b"\n")
                            self.wfile.flush()
                    else:
                        for final in updates:
                            pass
                        self.send_json(200, final)
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                ONLINE_SEARCH_SLOTS.release()
            return

        results = search(brief, filters)
        sources = [{"name": "Local catalog", "status": "ok", "found": len(results)}]
        self.send_json(200, review_results(brief, filters, use_ai, requirements, results, sources))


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
