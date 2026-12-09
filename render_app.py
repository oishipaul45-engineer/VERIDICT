from pathlib import Path

from fastapi.staticfiles import StaticFiles

from backend.main import app

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "frontend" / "dist"

if not (DIST / "index.html").exists():
    raise RuntimeError("Frontend build missing")

app.mount("/", StaticFiles(directory=str(DIST), html=True), name="frontend")
