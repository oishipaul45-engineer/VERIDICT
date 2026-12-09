"""Bound incoming HTTP bodies before FastAPI reads or parses them."""
import hmac
import os

from starlette.requests import Request
from starlette.responses import JSONResponse

from backend import browser_auth

DEFAULT_BODY_LIMIT = 128 * 1024
INSPECTION_BODY_LIMIT = 1_410_000  # Base64-encoded 1 MiB plus JSON metadata.
UPLOAD_BODY_LIMIT = 28_100_000  # Matches the authenticated 20 MiB document limit.


class RequestBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        request = Request(scope)
        configured = os.getenv("VERIDICT_RESOURCE_API_KEY", "")
        authorization = request.headers.get("authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        bearer_ok = bool(configured and token) and hmac.compare_digest(token.encode(), configured.encode())
        authenticated = bearer_ok or bool(browser_auth.session_for(request))
        limit = (UPLOAD_BODY_LIMIT if path == "/api/evidence/upload" and authenticated else
                 INSPECTION_BODY_LIMIT if path in ("/api/evidence/upload", "/api/evidence/inspect-document") else
                 DEFAULT_BODY_LIMIT)
        headers = scope.get("headers", [])
        lengths = [value for name, value in headers if name.lower() == b"content-length"]
        if lengths:
            try:
                if len(lengths) != 1 or int(lengths[0]) < 0 or int(lengths[0]) > limit:
                    await JSONResponse({"detail": "Request body too large"}, status_code=413)(scope, receive, send)
                    return
            except ValueError:
                await JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)(scope, receive, send)
                return
        chunks = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            body = message.get("body", b"")
            total += len(body)
            if total > limit:
                await JSONResponse({"detail": "Request body too large"}, status_code=413)(scope, receive, send)
                return
            chunks.append(body)
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
