import json
from fastapi import HTTPException
from backend.competition import app
from backend.studio import router as studio_router
from backend.market import snapshot, DB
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
    path = DB.parent / "forecasts.json"

    if not path.exists():
        raise HTTPException(503, "Train forecast model first")

    return json.loads(path.read_text(encoding="utf-8"))

@app.get("/api/competition/status")
def research_status():
    return {
        "mode": "live_market_research",
        "dataset_status": "MARKET_DATA_AVAILABLE",
        "analysis_ready": True,
        "external_market_data": True,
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
