import json
from fastapi import HTTPException
from backend.competition import app
from backend.studio import router as studio_router
from backend.market import snapshot, ROOT
from backend.core2 import router as core_router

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
