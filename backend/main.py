from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from backend.security.sentinel import inspect, history
app = FastAPI(title="VERIDICT")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
@app.get("/health")
def health():
    return {"status":"online", "analysis_ready":False, "sentinel_ready":True}
class Event(BaseModel):
    text: str = Field(min_length=1,max_length=20000)
@app.post("/api/shock")
def shock(event: Event):
    return inspect(event.text)
@app.get("/api/threats")
def threats():
    return history()

from backend.market import snapshot, DB
import json
from fastapi import HTTPException

@app.get("/api/market")
def market_data():
    return snapshot()

@app.get("/api/forecasts")
def forecast_data():
    path = DB.parent / "forecasts.json"
    if not path.exists():
        raise HTTPException(503, "Forecasts unavailable")
    return json.loads(path.read_text(encoding="utf-8"))


from backend.core2 import router as core2_router
app.include_router(core2_router)
