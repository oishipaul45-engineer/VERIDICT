"""Bound incoming HTTP bodies before FastAPI reads or parses them."""
import hmac
import os

from starlette.requests import Request
from starlette.responses import JSONResponse

from backend import browser_auth

DEFAULT_BODY_LIMIT = 128 * 1024
INSPECTION_BODY_LIMIT = 1_410_000  # Base64-encoded 1 MiB plus JSON metadata.
UPLOAD_BODY_LIMIT = 28_100_000  # Matches the authenticated 20 MiB document limit.


def body_limit(scope):
    path = scope.get("path", "")
    request = Request(scope)
    configured = os.getenv("VERIDICT_RESOURCE_API_KEY", "")
    authorization = request.headers.get("authorization", "")
    token = authorization[7:] if authorization.startswith("Bearer ") else ""
    bearer_ok = bool(configured and token) and hmac.compare_digest(token.encode(), configured.encode())
    authenticated = bearer_ok or bool(browser_auth.session_for(request))
    if path == "/api/evidence/upload" and authenticated:
        return UPLOAD_BODY_LIMIT
    if path in ("/api/evidence/upload", "/api/evidence/inspect-document"):
        return INSPECTION_BODY_LIMIT
    return DEFAULT_BODY_LIMIT


def length_error(headers, limit):
    lengths = [value for name, value in headers if name.lower() == b"content-length"]
    if not lengths:
        return None
    try:
        if len(lengths) != 1 or int(lengths[0]) < 0 or int(lengths[0]) > limit:
            return 413
    except ValueError:
        return 400
    return None


async def bounded_body(receive, limit):
    chunks = []
    total = 0
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return None, None
        if message["type"] != "http.request":
            continue
        body = message.get("body", b"")
        total += len(body)
        if total > limit:
            return None, 413
        chunks.append(body)
        if not message.get("more_body", False):
            return b"".join(chunks), None


class RequestBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = body_limit(scope)
        error = length_error(scope.get("headers", []), limit)
        body = None
        if error is None:
            body, error = await bounded_body(receive, limit)
        if error:
            detail = "Invalid Content-Length" if error == 400 else "Request body too large"
            await JSONResponse({"detail": detail}, status_code=error)(scope, receive, send)
            return
        if body is None:
            return
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
