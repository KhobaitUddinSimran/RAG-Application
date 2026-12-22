"""Vercel entry point for the existing Dataset Scout HTTP handler."""

from urllib.parse import parse_qs, urlsplit

from app import Handler


class handler(Handler):
    def trusted_host(self):
        return bool(self.headers.get("Host"))

    def request_origin(self):
        host = self.headers.get("X-Forwarded-Host") or self.headers["Host"]
        scheme = self.headers.get("X-Forwarded-Proto", "https")
        return f"{scheme}://{host}"

    def request_path(self):
        url = urlsplit(self.path)
        if url.path in {"/api", "/api/", "/api/index"}:
            # Vercel may pass the rewrite destination instead of the original URL.
            return parse_qs(url.query).get("__scout_route", ["/api"])[-1]
        return url.path
