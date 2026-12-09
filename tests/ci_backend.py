"""Offline synthetic market fixture and API server for CI browser tests only."""
import math
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.market import DB, GROUPS


def seed():
    DB.parent.mkdir(parents=True, exist_ok=True)
    symbols = [symbol + ".NS" for group in GROUPS.values() for symbol in group] + ["^NSEI"]
    start = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())
    with sqlite3.connect(DB) as conn:
        conn.execute("CREATE TABLE prices(symbol TEXT, ts INTEGER, close REAL, adjusted REAL, volume INTEGER, PRIMARY KEY(symbol, ts))")
        conn.execute("CREATE TABLE sources(symbol TEXT PRIMARY KEY, sector TEXT, url TEXT, fetched_at TEXT)")
        for index, symbol in enumerate(symbols):
            sector = next((name for name, group in GROUPS.items() if symbol.removesuffix('.NS') in group), "Benchmark")
            conn.execute("INSERT INTO sources VALUES (?, ?, ?, ?)",
                         (symbol, sector, "https://example.invalid/synthetic", "2026-01-01T00:00:00Z"))
            for day in range(500):
                price = 100 * math.exp(day * 0.0002 + 0.02 * math.sin(day / 17 + index))
                conn.execute("INSERT INTO prices VALUES (?, ?, ?, ?, ?)",
                             (symbol, start + day * 86400, price, price, 1000))


if __name__ == "__main__":
    if "--seed" in sys.argv:
        seed()
    else:
        import uvicorn
        if os.getenv("VERIDICT_TEST_STATIC"):
            from render_app import app
        else:
            from backend.main import app
        from backend import (
            evidence,
            evidence_v162,
            history_v2,
            official_v16,
            security_v20,
            shocklab_v17,
            studio,
            tribunal_v11,
        )

        fixture_dir = DB.parent
        history_v2.CACHE = fixture_dir / "history-cache"
        history_v2.CACHE.mkdir(exist_ok=True)
        studio.DB = fixture_dir / "studio.sqlite3"
        studio.OFFICIAL = fixture_dir / "official-files"
        studio.OFFICIAL.mkdir(exist_ok=True)
        evidence.STORE = fixture_dir / "uploaded-evidence"
        evidence.STORE.mkdir(exist_ok=True)
        official_v16.DB = fixture_dir / "official.sqlite3"
        official_v16.STORE = fixture_dir / "official-evidence"
        official_v16.STORE.mkdir(exist_ok=True)
        evidence_v162.STORE = official_v16.STORE
        security_v20.STORE = official_v16.STORE
        security_v20.ROOT = fixture_dir
        shocklab_v17.ROOT = fixture_dir

        def offline_history(symbol):
            raise RuntimeError("External history disabled for CI fixture")

        history_v2.fetch_long_history = offline_history
        tribunal_v11.news = lambda symbol: {"items": [], "quarantined": [], "status": "fixture_offline"}
        uvicorn.run(app, host=os.getenv("VERIDICT_TEST_HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
