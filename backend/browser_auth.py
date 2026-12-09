"""Ephemeral, process-local evaluator sessions and basic request throttling."""
import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

COOKIE = "veridict_session"
SESSION_SECONDS = 1800
WINDOW_SECONDS = 60
LOGIN_LIMIT = 5
REQUEST_LIMIT = 120
MAX_SESSIONS = 1000
MAX_CLIENTS = 4096
_sessions = {}
_rates = defaultdict(deque)
_lock = threading.Lock()


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def same_origin(request: Request):
    origin = request.headers.get("origin", "")
    scheme = "https" if os.getenv("RENDER") else request.url.scheme
    return bool(origin) and hmac.compare_digest(origin, f"{scheme}://{request.headers.get('host', '')}")


def rate_allowed(request: Request, category: str, limit: int, global_limit=False):
    now = time.monotonic()
    key = (category, "global" if global_limit else (request.client.host if request.client else "unknown"))
    with _lock:
        for k in list(_rates):
            if not _rates[k] or now - _rates[k][-1] >= WINDOW_SECONDS:
                del _rates[k]
        if key not in _rates and len(_rates) >= MAX_CLIENTS:
            return False
        events = _rates[key]
        while events and now - events[0] >= WINDOW_SECONDS:
            events.popleft()
        if len(events) >= limit:
            return False
        events.append(now)
        return True


def session_for(request: Request):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 128:
        return None
    key = _digest(token)
    with _lock:
        session = _sessions.get(key)
        password = os.getenv("VERIDICT_EVALUATOR_PASSWORD", "")
        if (session and password and session["expires"] > time.monotonic()
                and hmac.compare_digest(session["password_hash"], _digest(password))):
            return session.copy()
        _sessions.pop(key, None)
    return None


def csrf_valid(request: Request, session):
    supplied = request.headers.get("x-csrf-token", "")
    return same_origin(request) and bool(supplied) and hmac.compare_digest(supplied, session["csrf"])


def response(data, status=200):
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


async def login(request: Request):
    if not rate_allowed(request, "login", LOGIN_LIMIT):
        return response({"detail": "Too many login attempts; try again later"}, 429)
    if not same_origin(request):
        return response({"detail": "Invalid origin"}, 403)
    configured = os.getenv("VERIDICT_EVALUATOR_PASSWORD", "")
    if not configured:
        return response({"detail": "Evaluator sign-in is not configured"}, 503)
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        return response({"detail": "JSON required"}, 415)
    body = await request.body()
    if len(body) > 4096:
        return response({"detail": "Request too large"}, 413)
    try:
        import json
        supplied = json.loads(body).get("password", "")
    except (ValueError, AttributeError):
        supplied = ""
    if not isinstance(supplied, str) or not hmac.compare_digest(supplied.encode(), configured.encode()):
        return response({"detail": "Invalid credentials"}, 401)
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    now = time.monotonic()
    with _lock:
        for key in list(_sessions):
            if _sessions[key]["expires"] <= now:
                del _sessions[key]
        if len(_sessions) >= MAX_SESSIONS:
            return response({"detail": "Session capacity reached"}, 503)
        old_token = request.cookies.get(COOKIE, "")
        if old_token and len(old_token) <= 128:
            _sessions.pop(_digest(old_token), None)
        _sessions[_digest(token)] = {"csrf": csrf, "expires": now + SESSION_SECONDS,
                                    "password_hash": _digest(configured)}
    result = response({"authenticated": True, "csrf_token": csrf, "expires_in": SESSION_SECONDS})
    result.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                      secure=bool(os.getenv("RENDER")) or request.url.scheme == "https",
                      samesite="strict", path="/")
    return result


def logout(request: Request, session):
    if not session or not csrf_valid(request, session):
        return response({"detail": "Invalid session or CSRF token"}, 403)
    with _lock:
        _sessions.pop(_digest(request.cookies.get(COOKIE, "")), None)
    result = response({"authenticated": False})
    result.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict",
                         secure=bool(os.getenv("RENDER")) or request.url.scheme == "https")
    return result
