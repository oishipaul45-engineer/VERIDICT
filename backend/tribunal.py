import json
import hashlib
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException
from backend.market import snapshot, ROOT, UNIVERSE

router = APIRouter(prefix="/api/tribunal")


def adjudicate(evidence):
    votes = []
    for item in evidence:
        if item["vote"] is not None:
            votes.append(item["vote"])

    if len(votes) < 2:
        return "INCONCLUSIVE"

    score = sum(votes) / len(votes)

    if score > 0.25:
        return "UPSIDE THESIS"
    if score < -0.25:
        return "DOWNSIDE THESIS"
    return "CONTESTED"


@router.get("/{symbol}")
def tribunal(symbol: str):
    symbol = symbol.upper()
    if not symbol.endswith(".NS"):
        symbol += ".NS"

    if symbol not in UNIVERSE:
        raise HTTPException(404, "Unknown research subject")

    rows = {r["symbol"]: r for r in snapshot()}
    stock = rows.get(symbol)
    index = rows.get("^NSEI")

    if not stock or not index:
        raise HTTPException(503, "Market evidence unavailable")

    path = ROOT / "data" / "forecasts.json"

    if not path.exists():
        raise HTTPException(503, "Forecast unavailable")

    report = json.loads(path.read_text(encoding="utf-8"))
    forecast = next(
        (f for f in report["forecasts"]
         if f["symbol"] == symbol), None
    )

    if not forecast:
        raise HTTPException(503, "Company forecast unavailable")

    if (forecast["as_of"] != stock["as_of"][:10]
            or forecast["fetched_at"] != stock["fetched_at"]
            or stock["as_of"][:10] != index["as_of"][:10]):
        raise HTTPException(409, "Market and forecast dates disagree")

    probability = forecast["probability_outperform"]
    relative = forecast["relative_return_20d"] * 100
    volatility = stock["annualized_volatility_pct"]
    index_vol = index["annualized_volatility_pct"]

    evidence = [
        {
            "id": "E01",
            "title": "Relative market momentum",
            "value": round(relative, 3),
            "unit": "%",
            "source": stock["source"],
            "benchmark": index["source"],
            "vote": 1 if relative > 1 else -1 if relative < -1 else 0,
            "method": "20-session relative adjusted-price return"
        },
        {
            "id": "E02",
            "title": "Calibrated model probability",
            "value": round(probability * 100, 3),
            "unit": "%",
            "source": forecast["source"],
            "benchmark": forecast["benchmark_source"],
            "vote": 1 if probability > .52 else -1 if probability < .48 else 0,
            "method": report["model"]
        },
        {
            "id": "E03",
            "title": "Historical annualised volatility",
            "value": round(volatility, 3),
            "unit": "%",
            "source": stock["source"],
            "benchmark": index["source"],
            "vote": None,
            "method": "60-session historical volatility; not directional evidence"
        }
    ]

    bull = []
    bear = []

    if relative > 0:
        bull.append({
            "text": f"Relative momentum is positive at {relative:.2f}%.",
            "evidence": ["E01"]
        })
    else:
        bear.append({
            "text": f"Relative momentum is {relative:.2f}%.",
            "evidence": ["E01"]
        })

    if probability >= .5:
        bull.append({
            "text": f"Model estimates {probability:.2%} probability of outperforming Nifty 50.",
            "evidence": ["E02"]
        })
    else:
        bear.append({
            "text": f"Model estimates only {probability:.2%} probability of outperforming Nifty 50.",
            "evidence": ["E02"]
        })

    if volatility > index_vol:
        bear.append({
            "text": f"Historical volatility of {volatility:.2f}% exceeds benchmark volatility of {index_vol:.2f}%. This indicates risk, not direction.",
            "evidence": ["E03"]
        })

    forensic = [
        {
            "text": "Market and forecast timestamps are consistent.",
            "evidence": ["E01", "E02"]
        },
        {
            "text": "Momentum and model forecasts share underlying price data and are not independent confirmations.",
            "evidence": ["E01", "E02"]
        },
        {
            "text": "No verified company filings or news passages are available in this analysis.",
            "evidence": []
        }
    ]

    verdict = adjudicate(evidence)
    experiments = []

    for item in evidence:
        remaining = [e for e in evidence if e["id"] != item["id"]]
        revised = adjudicate(remaining)
        experiments.append({
            "removed": item["id"],
            "title": item["title"],
            "verdict": revised,
            "survived": revised == verdict
        })

    stability = sum(e["survived"] for e in experiments) / len(experiments)

    result = {
        "symbol": symbol,
        "as_of": stock["as_of"],
        "fetched_at": stock["fetched_at"],
        "mode": "Deterministic analytical agents",
        "probability": probability,
        "horizon_sessions": forecast["horizon_sessions"],
        "verdict": verdict,
        "agents": [
            {"name": "Bull", "claims": bull},
            {"name": "Bear", "claims": bear},
            {"name": "Forensic", "claims": forensic}
        ],
        "evidence": evidence,
        "survival": experiments,
        "stability": stability,
        "judge": {
            "reason": "Directional evidence is assessed with explicit thresholds. Volatility is treated as risk, not a directional vote.",
            "contradiction": evidence[0]["vote"] * evidence[1]["vote"] < 0,
            "limitations": report["limitations"],
            "warning": "Stability is a heuristic evidence-ablation score, not forecast confidence."
        }
    }

    result["audit_id"] = hashlib.sha256(
        json.dumps(result, sort_keys=True).encode()
    ).hexdigest()[:16]

    result["generated_at"] = datetime.now(timezone.utc).isoformat()

    return result
