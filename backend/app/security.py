"""Keep the local server private to the app itself.

The server listens on 127.0.0.1, but any web page open in the person's browser can still try to reach
it. Two checks stop that:

* Host check: only loopback names are served, which defeats "DNS rebinding" (a hostile site whose
  name is pointed at 127.0.0.1 so the browser treats our API as same-origin and lets it read data).
* Origin check: a browser always names the page that sent a request that changes data. If that page
  is not this app (same host and port), the request is refused. Tools without an Origin header
  (curl, tests, the app's own helpers) are unaffected, and so are reads, which the browser's own
  cross-site rules already protect.
"""
from urllib.parse import urlsplit

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

CSP = (
    "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


def _hostname(host: str) -> str:
    try:
        return (urlsplit(f"//{host}").hostname or "").lower()
    except ValueError:
        return ""


class LocalOnly:
    """ASGI middleware: Host and Origin checks plus a few protective response headers."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        host = headers.get("host", "")
        origin = headers.get("origin")

        problem = None
        if _hostname(host) not in LOOPBACK:
            problem = (400, "This server only answers requests addressed to the local machine.")
        elif scope["method"] not in SAFE_METHODS and origin is not None and urlsplit(origin).netloc != host:
            problem = (403, "Requests that change data must come from the WiWiPhotography window itself.")
        if problem:
            return await self._reject(send, *problem)

        is_api = scope["path"].startswith("/api")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                extra = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                ]
                if is_api:
                    # Never from the browser's memory: the number of a deleted document can be given to a new one, and
                    # "Open original" would then show the old file.
                    extra.append((b"cache-control", b"no-store"))
                else:  # the app's own pages (uploaded files are served from /api untouched)
                    extra.append((b"content-security-policy", CSP.encode()))
                    extra.append((b"cache-control", b"no-cache"))  # ask again, so an updated app never shows old pages
                message = {**message, "headers": [*message.get("headers", []), *extra]}
            await send(message)

        await self.app(scope, receive, send_with_headers)

    @staticmethod
    async def _reject(send, status: int, text: str):
        body = text.encode()
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [(b"content-type", b"text/plain; charset=utf-8"), (b"content-length", str(len(body)).encode())],
            }
        )
        await send({"type": "http.response.body", "body": body})
