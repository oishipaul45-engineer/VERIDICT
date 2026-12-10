import hmac
import json
import logging
import os
import re
import threading
from contextlib import asynccontextmanager

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from backend import browser_auth
from backend.competition import app
from backend.core2 import router as core_router
from backend.market import ROOT, refresh, snapshot
from backend.request_limits import RequestBodyLimit
from backend.studio import router as studio_router

disabled = {
    "/health",
    "/api/market",
    "/api/forecasts",
    "/api/core/refresh",
    "/api/core/sentinel",
    "/api/competition/status",
    "/api/competition/analyse",
    "/api/competition/feed"
}

app.router.routes[:] = [
    r for r in app.router.routes
    if getattr(r, "path", "") not in disabled
]

app.title = "VERIDICT Live Research Studio"


_worker_lock = threading.Lock()
_workers = {}


def _start_worker(name, target):
    with _worker_lock:
        previous = _workers.get(name)
        if previous is not None and previous.is_alive():
            return
        worker = threading.Thread(target=target, name=name, daemon=True)
        _workers[name] = worker
        try:
            worker.start()
        except Exception:
            _workers.pop(name, None)
            raise


def bootstrap_market_on_render():
    """Populate ephemeral Render instances without delaying the HTTP server."""
    if not os.getenv("RENDER"):
        return

    def worker():
        while True:
            try:
                refresh()
            except Exception:
                logging.getLogger(__name__).exception("Market refresh failed; will retry")
            threading.Event().wait(3600)

    _start_worker("market-bootstrap", worker)


def bootstrap_evidence_on_render():
    if not os.getenv("RENDER"):
        return

    def worker():
        from backend.official_bootstrap import refresh_manifest
        while True:
            try:
                refresh_manifest()
            except Exception:
                logging.getLogger(__name__).exception("Evidence bootstrap failed; will retry")
            threading.Event().wait(3600)

    _start_worker("evidence-bootstrap", worker)


@asynccontextmanager
async def lifespan(_app):
    for bootstrap in (bootstrap_market_on_render, bootstrap_evidence_on_render):
        try:
            bootstrap()
        except Exception:
            logging.getLogger(__name__).exception("Background bootstrap could not start")
    yield


app.router.lifespan_context = lifespan



# Only these method/route pairs are public. Path parameters are single segments.
PUBLIC_ROUTES = {
    "GET": [r"/api/market", r"/api/forecasts", r"/api/competition/status",
            r"/api/history/[^/]+", r"/api/calendar/(?:available|day)/[^/]+",
            r"/api/tribunal-v11/evidence/[^/]+", r"/api/forecast-v21/explain/[^/]+",
            r"/api/evidence/explain/[^/]+/[^/]+", r"/api/security-v20/documents/[^/]+",
            r"/api/security-v20/benchmark", r"/api/core/risk", r"/api/official-v16/status",
            r"/api/accessibility-v15/explain/[^/]+/[^/]+", r"/api/accessibility-v15/validation"],
    "POST": [r"/api/core/sentinel", r"/api/evidence/search", r"/api/evidence/inspect-document",
             r"/api/studio/inspect-feed", r"/api/studio/search", r"/api/official-v16/(?:search|verify)", r"/api/security-v20/(?:inspect|citation)",
             r"/api/tribunal-v11/investigate", r"/api/forecast-v21/reassess",
             r"/api/shocklab-v17/analyse", r"/api/risk-v18/analyse"],
}
# These routes can invoke Gemini, directly or through semantic screening.
EXPENSIVE_ROUTES = {
    "/api/security-v20/inspect", "/api/tribunal-v11/investigate",
    "/api/shocklab-v17/analyse", "/api/forecast-v21/reassess",
    "/api/intelligence/investigate", "/api/v4/tribunal", "/api/studio/ai-analyse",
    "/api/hybrid-security/inspect", "/api/hybrid-security/regression",
    "/api/sentinel-v13/event", "/api/sentinel-v13/benchmark",
    "/api/official-v16/import",
}
_gemini_slots = threading.BoundedSemaphore(2)



def research_access_error(request):
    path, method = request.url.path, request.method
    public = any(re.fullmatch(pattern, path) for pattern in PUBLIC_ROUTES.get(method, []))
    configured = os.getenv("VERIDICT_RESOURCE_API_KEY", "")
    supplied = request.headers.get("Authorization", "")
    token = supplied[7:] if supplied.startswith("Bearer ") else ""
    bearer_ok = bool(configured and token) and hmac.compare_digest(token.encode(), configured.encode())
    session = browser_auth.session_for(request)
    if not public and not bearer_ok and not session:
        return JSONResponse({"detail": "Resource authentication required"}, status_code=401,
                            headers={"WWW-Authenticate": "Bearer"})
    if session and not bearer_ok and method not in ("GET", "HEAD", "OPTIONS") and not browser_auth.csrf_valid(request, session):
        return JSONResponse({"detail": "Invalid CSRF token or origin"}, status_code=403)
    if public and not bearer_ok and not session and not browser_auth.rate_allowed(request, "research", browser_auth.REQUEST_LIMIT):
        return JSONResponse({"detail": "Too many research requests"}, status_code=429, headers={"Retry-After": "60"})
    return None

@app.middleware("http")
async def protect_resource_operations(request: Request, call_next):
    path, method = request.url.path, request.method
    if path == "/api/auth/login" and method == "POST":
        return await browser_auth.login(request)
    if path == "/api/auth/session" and method == "GET":
        session = browser_auth.session_for(request)
        return browser_auth.response({"authenticated": bool(session), **({"csrf_token": session["csrf"]} if session else {})})
    if path == "/api/auth/logout" and method == "POST":
        return browser_auth.logout(request, browser_auth.session_for(request))
    if not path.startswith("/api/") or method == "OPTIONS":
        return await call_next(request)

    error = research_access_error(request)
    if error is not None:
        return error
    if path in EXPENSIVE_ROUTES:
        if (not browser_auth.rate_allowed(request, "gemini-client", 10)
                or not browser_auth.rate_allowed(request, "gemini-global", 30, global_limit=True)):
            return JSONResponse({"detail": "Gemini request limit reached"}, status_code=429, headers={"Retry-After": "60"})
        if not _gemini_slots.acquire(blocking=False):
            return JSONResponse({"detail": "Gemini capacity reached"}, status_code=429, headers={"Retry-After": "5"})
        try:
            return await call_next(request)
        finally:
            _gemini_slots.release()
    return await call_next(request)

app.include_router(studio_router)
app.include_router(core_router)

@app.get("/health")
def health():
    return {
        "status": "online",
        "mode": "live_market_research",
        "paper_only": True,
        "market_symbols": len(snapshot())
    }

@app.get("/api/market")
def market():
    return snapshot()

@app.get("/api/forecasts")
def forecasts():
    path = ROOT / "data" / "forecasts.json"

    if not path.exists():
        raise HTTPException(503, "Production forecast artifact is unavailable")

    return json.loads(path.read_text(encoding="utf-8"))

@app.get("/api/competition/status")
def research_status():
    rows = snapshot()
    symbols = {row["symbol"] for row in rows}
    forecast_symbols = set()
    try:
        report = forecasts()
        forecast_symbols = {r["symbol"] for r in report.get("forecasts", [])
                            if isinstance(r, dict) and isinstance(r.get("symbol"), str)}
    except (HTTPException, OSError, ValueError, AttributeError, TypeError):
        pass
    sufficient = {r["symbol"] for r in rows if r.get("records", 0) >= 101}
    ready = "^NSEI" in sufficient and bool((sufficient & forecast_symbols) - {"^NSEI"})
    return {
        "mode": "live_market_research",
        "dataset_status": "MARKET_DATA_AVAILABLE" if symbols else "MARKET_DATA_UNAVAILABLE",
        "analysis_ready": ready,
        "market_symbols": len(symbols),
        "benchmark_available": "^NSEI" in symbols,
        "forecast_artifact_available": bool(forecast_symbols),
        "companies_with_history_and_forecast": len((sufficient & forecast_symbols) - {"^NSEI"}),
        "external_market_data": bool(symbols),
        "paper_only": True,
        "disclosure": "Research and education only. Not investment advice."
    }

from backend.research import router as research_router

app.include_router(research_router)

from backend.intelligence import router as intelligence_router

app.include_router(intelligence_router)

from backend.evidence import router as evidence_router

app.include_router(evidence_router)

from backend.adversarial_v4 import router as adversarial_v4_router

app.include_router(adversarial_v4_router)

from backend.advanced import router as advanced_router

app.include_router(advanced_router)

from backend.history_v2 import router as history_v2_router

app.include_router(history_v2_router)

from backend.calendar_v3 import router as calendar_router

app.include_router(calendar_router)


from backend.risk_v8 import router as risk_v8_router

app.include_router(risk_v8_router)


from backend.tribunal_v11 import router as tribunal_v11_router

app.include_router(tribunal_v11_router)


from backend.sentinel_v13 import router as sentinel_v13_router

app.include_router(sentinel_v13_router)

from backend.hybrid_security import router as hybrid_security_router

app.include_router(hybrid_security_router)

from backend.accessibility_v15 import router as accessibility_v15_router

app.include_router(accessibility_v15_router)

# VERIDICT_OFFICIAL_V16
from backend.official_v16 import router as official_v16_router

app.include_router(official_v16_router)

# VERIDICT_EVIDENCE_V162
from backend.evidence_v162 import router as evidence_v162_router

app.include_router(evidence_v162_router)

# VERIDICT_SHOCKLAB_V17
from backend.shocklab_v17 import router as shocklab_v17_router

app.include_router(shocklab_v17_router)

# VERIDICT_RISK_V18
from backend.risk_v18 import router as risk_v18_router

app.include_router(risk_v18_router)

# VERIDICT_SECURITY_V20
from backend.security_v20 import router as security_v20_router

app.include_router(security_v20_router)

# VERIDICT_FORECAST_V21
from backend.forecast_v21 import router as forecast_v21_router

app.include_router(forecast_v21_router)

# Outermost ASGI middleware: enforce limits even for auth handlers.
app.add_middleware(RequestBodyLimit)

# Research quality integration
from backend.research_integration import router as research_quality_router

app.include_router(research_quality_router)
