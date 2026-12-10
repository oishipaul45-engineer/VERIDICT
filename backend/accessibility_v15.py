import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.market import UNIVERSE
from backend.sentinel_v13 import forecast_snapshot

router=APIRouter(prefix="/api/accessibility-v15")

ROOT=Path(__file__).resolve().parent.parent

@router.get("/validation")
def validation():
    path=ROOT/"data"/"expanded_validation.json"

    if not path.exists():
        raise HTTPException(
            404,"Validation report unavailable"
        )

    return json.loads(
        path.read_text(encoding="utf-8")
    )

@router.get("/explain/{symbol}/{language}")
def explain(symbol:str,language:str):
    symbol=symbol.upper()

    if symbol not in UNIVERSE:
        raise HTTPException(404,"Unknown company")

    forecast=forecast_snapshot(symbol)

    p=(
        forecast.get("probability_outperform")
        if forecast else None
    )

    if p is None:
        texts={
            "en":"A validated forecast is not available for this company.",
            "bn":"এই কোম্পানির জন্য যাচাইকৃত পূর্বাভাস এখনও উপলব্ধ নয়।",
            "hi":"इस कंपनी के लिए सत्यापित पूर्वानुमान अभी उपलब्ध नहीं है।"
        }
    else:
        probability=f"{100*float(p):.1f}%"

        texts={
            "en":f"The model estimates a {probability} probability that {symbol} will outperform the Nifty 50 over the next 20 trading sessions. This is not a guarantee or investment recommendation.",
            "bn":f"মডেলের অনুমান অনুযায়ী, আগামী ২০টি ট্রেডিং সেশনে {symbol} নিফটি ৫০-এর তুলনায় ভালো ফল করার সম্ভাবনা {probability}। এটি কোনো নিশ্চয়তা বা বিনিয়োগের পরামর্শ নয়।",
            "hi":f"मॉडल के अनुसार अगले 20 कारोबारी सत्रों में {symbol} के निफ्टी 50 से बेहतर प्रदर्शन करने की संभावना {probability} है। यह कोई गारंटी या निवेश सलाह नहीं है।"
        }

    if language not in texts:
        raise HTTPException(400,"Unsupported language")

    return {
        "symbol":symbol,
        "language":language,
        "explanation":texts[language],
        "forecast_available":p is not None,
        "paper_only":True
    }
