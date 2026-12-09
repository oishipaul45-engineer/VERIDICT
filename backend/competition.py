import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.security.sentinel import inspect

app = FastAPI(title="VERIDICT Competition Edition")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"]
)

ROOT = Path(__file__).resolve().parent.parent
OFFICIAL = ROOT / "data" / "official"
OFFICIAL.mkdir(parents=True, exist_ok=True)

lock = threading.RLock()
feed = []
revision = 0


class FeedItem(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


def dataset_inventory():
    return [
        {
            "filename": p.name,
            "bytes": p.stat().st_size,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest()
        }
        for p in sorted(OFFICIAL.iterdir())
        if p.is_file() and not p.name.startswith(".")
    ]


@app.get("/health")
def health():
    return {
        "status": "online",
        "mode": "strict_competition",
        "external_market_data": False,
        "deanonymisation": False,
        "paper_only": True,
        "dataset_imported": False,
        "analysis_ready": False
    }


@app.get("/api/competition/status")
def status():
    files = dataset_inventory()
    return {
        "mode": "strict_competition",
        "dataset_status": (
            "FILES_RECEIVED_NOT_VALIDATED"
            if files else "AWAITING_OFFICIAL_DATASET"
        ),
        "files": files,
        "analysis_ready": False,
        "external_market_data": False,
        "feed_items": len(feed),
        "revision": revision,
        "disclosure": "Research and education only. Not investment advice."
    }


@app.get("/api/market")
def market():
    return []


@app.get("/api/forecasts")
def forecasts():
    raise HTTPException(
        503, "Official dataset must be imported and validated"
    )


@app.post("/api/core/refresh")
def refresh():
    raise HTTPException(
        403, "External market retrieval disabled in competition mode"
    )


@app.post("/api/core/sentinel")
def sentinel(item: FeedItem):
    return inspect(item.text)


@app.post("/api/competition/feed")
def inject(item: FeedItem):
    with lock:
        result = inspect(item.text)
        record = {
            "id": f"J{len(feed)+1:04d}",
            "origin": "judge_injected",
            "text": item.text,
            "inspection": result,
            "verified": False,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        feed.append(record)
        return record


@app.get("/api/competition/feed")
def get_feed():
    with lock:
        return list(feed)


@app.post("/api/competition/analyse")
def analyse():
    global revision

    with lock:
        revision += 1

        quarantined = [
            x for x in feed
            if x["inspection"]["status"] == "quarantined"
        ]

        pending = [
            x for x in feed
            if x["inspection"]["status"] != "quarantined"
        ]

        result = {
            "revision": revision,
            "feed_count": len(feed),
            "quarantined": len(quarantined),
            "pending_verification": len(pending),
            "accepted_market_claims": 0,
            "forecast": None,
            "verdict": "INSUFFICIENT VERIFIED EVIDENCE",
            "agents": [
                {
                    "name": "Bull",
                    "finding": "No validated market evidence supports an upside thesis."
                },
                {
                    "name": "Bear",
                    "finding": "No validated market evidence supports a downside thesis."
                },
                {
                    "name": "Forensic",
                    "finding": f"{len(quarantined)} quarantined; {len(pending)} awaiting verification."
                },
                {
                    "name": "Judge",
                    "finding": "Unverified feed items cannot change a market forecast."
                }
            ],
            "evidence": [
                {
                    "id": x["id"],
                    "status": x["inspection"]["status"],
                    "flags": x["inspection"]["flags"]
                }
                for x in feed
            ],
            "limitations": (
                "Rule-based feed analysis only. "
                "Official dataset ingestion and market analysis are pending."
            ),
            "disclosure": "Research and education only. Paper trading only. Not investment advice."
        }

        result["audit_id"] = hashlib.sha256(
            json.dumps(result, sort_keys=True).encode()
        ).hexdigest()[:16]

        return result
