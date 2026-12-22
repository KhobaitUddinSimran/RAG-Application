import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread
import unittest
from unittest.mock import patch

from api.index import handler


class VercelHandlerTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        worker = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        self.client = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        self.addCleanup(self.client.close)

    def request(self, method, path, body=None, origin=None):
        headers = {"Host": "internal", "X-Forwarded-Host": "scout.vercel.app"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if origin is not None:
            headers["Origin"] = origin
        self.client.request(method, path, body, headers)
        return self.client.getresponse()

    def test_root_and_catalog_survive_rewrite(self):
        with self.request("GET", "/api?__scout_route=/") as response:
            self.assertEqual(response.status, 200)
            self.assertIn(b"Dataset Scout", response.read())
        with self.request("GET", "/api/catalog") as response:
            self.assertEqual(response.status, 200)
            self.assertGreater(json.load(response)["count"], 0)

    def test_stream_accepts_the_public_origin_and_rejects_other_origins(self):
        path = "/api?__scout_route=/api/search/stream"
        body = json.dumps({"brief": "retinal images", "mode": "online"})
        with self.request("POST", path, body, "https://example.org") as response:
            self.assertEqual(response.status, 403)
            response.read()
        updates = [{"stage": "searching"}, {"stage": "complete"}]
        with patch("app.progressive_search", return_value=(item for item in updates)):
            with self.request("POST", path, body, "https://scout.vercel.app") as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Content-Type"), "application/x-ndjson; charset=utf-8")
                self.assertEqual([json.loads(line) for line in response], updates)
