import hashlib
import json
import logging
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.evidence_v162 import collect_verified
from backend.hybrid_security import inspect
from backend.market import UNIVERSE
from backend.research import history
from backend.sentinel_v13 import forecast_snapshot

router = APIRouter(prefix="/api/shocklab-v17")
ROOT = Path(__file__).resolve().parents[1]

OFFICIAL = {
    "rbi.org.in", "www.rbi.org.in", "rbidocs.rbi.org.in",
    "nseindia.com", "www.nseindia.com",
    "nsearchives.nseindia.com", "archives.nseindia.com",
    "bseindia.com", "www.bseindia.com",
    "sebi.gov.in", "www.sebi.gov.in"
}


class Shock(BaseModel):
    symbol: str
    text: str = Field(min_length=5, max_length=12000)
    source_url: str = Field(default="", max_length=2000)
    market_shock_pct: float = Field(default=-2, ge=-20, le=20)
    horizon: int = Field(default=5, ge=1, le=20)


def norm(text):
    return re.sub(r"\s+", " ", str(text)).strip().casefold()


def authentication(symbol, text, url):
    try:
        parsed = urlparse(url)

        allowed = (
            parsed.scheme == "https"
            and parsed.hostname in OFFICIAL
            and not parsed.username
            and not parsed.password
            and parsed.port in (None, 443)
        )
    except ValueError:
        allowed = False

    result = {
        "official_host": allowed,
        "document_verified": False,
        "event_content_verified": False,
        "publication_date_verified": False,
        "company_identity_verified": False,
        "evidence_id": None,
        "status": "unverified"
    }

    if not allowed:
        return result

    result["status"] = "official_host_only"

    for row in collect_verified(symbol, limit=8):

        if row.get("source_url") != url:
            continue

        result["document_verified"] = True

        if len(norm(text)) >= 30 and norm(text) in norm(row["text"]):
            result.update({
                "event_content_verified": True,
                "evidence_id": row["id"],
                "locator": row.get("locator"),
                "sha256": row.get("sha256"),
                "status": "original_page_quote_verified"
            })
            break

    return result


def category(text):
    rules = [
        ("Monetary policy", r"repo rate|interest rate|rate hike|rate cut|rbi|monetary"),
        ("Energy shock", r"crude oil|oil price|energy crisis|opec"),
        ("Company earnings", r"earnings|quarterly|net profit|revenue|results"),
        ("Regulatory development", r"sebi|regulation|regulatory|penalty"),
        ("Market disruption", r"crash|recession|war|market selloff")
    ]

    for name, pattern in rules:
        if re.search(pattern, text.casefold()):
            return name

    return "General financial event"


def aligned(symbol):
    stock = history(symbol)
    market = history("^NSEI")

    dates = sorted(set(stock) & set(market))

    dates = [
        d for d in dates
        if stock[d] > 0 and market[d] > 0
        and np.isfinite(stock[d])
        and np.isfinite(market[d])
    ]

    if len(dates) < 100:
        raise ValueError("Insufficient aligned market observations")

    p = np.asarray([stock[d] for d in dates], dtype=float)
    b = np.asarray([market[d] for d in dates], dtype=float)

    return dates, np.diff(np.log(p)), np.diff(np.log(b))


def sensitivity(stock, market):
    variance = float(np.var(market))

    if variance < 1e-12:
        return 0.0

    return float(
        np.mean(
            (stock - stock.mean()) *
            (market - market.mean())
        ) / variance
    )


def date_label(value):
    return datetime.fromtimestamp(
        int(value), UTC
    ).strftime("%Y-%m-%d")


def scenario(stock, market, shock, horizon):
    stock = stock[-504:]
    market = market[-504:]

    beta = sensitivity(stock, market)

    correlation = (float(np.corrcoef(stock, market)[0, 1])
                   if np.std(stock) > 1e-12 and np.std(market) > 1e-12
                   else 0.0)

    if not np.isfinite(correlation):
        correlation = 0.0

    residual = stock - beta * market
    residual = residual - residual.mean()

    shock_log = np.log1p(shock / 100)

    rng = np.random.default_rng(17)

    windows = np.convolve(
        residual,
        np.ones(horizon),
        mode="valid"
    )

    draws = rng.choice(
        windows,
        size=4000,
        replace=True
    )

    simulations = beta * shock_log + draws
    returns = np.expm1(simulations) * 100
    relative = simulations - shock_log

    low, median, high = np.percentile(
        returns, [5, 50, 95]
    )

    return {
        "beta": round(beta, 4),
        "correlation": round(correlation, 4),
        "observations": len(stock),
        "annualized_volatility_pct": round(
            float(np.std(stock) * np.sqrt(252) * 100), 3
        ),
        "estimated_return_pct": round(float(median), 3),
        "lower_90_pct": round(float(low), 3),
        "upper_90_pct": round(float(high), 3),
        "scenario_probability_outperform": round(
            float(np.mean(relative > 0)), 4
        ),
        "scenario_probability_loss": round(
            float(np.mean(returns < 0)), 4
        ),
        "simulation_count": len(returns),
        "horizon_sessions": horizon,
        "method": "Historical beta and moving-block residual resampling"
    }


def historical_matches(dates, stock, market, shock, horizon):
    target = np.log1p(shock / 100)
    candidates = []

    for i in range(len(market) - horizon + 1):

        mr = float(np.sum(market[i:i+horizon]))
        sr = float(np.sum(stock[i:i+horizon]))

        candidates.append({
            "start": date_label(dates[i]),
            "end": date_label(dates[i+horizon]),
            "market_return_pct": round(float(np.expm1(mr) * 100), 3),
            "company_return_pct": round(float(np.expm1(sr) * 100), 3),
            "distance": abs(mr - target),
            "index": i
        })

    candidates.sort(key=lambda x: x["distance"])

    selected = []

    for row in candidates:

        if any(
            abs(row["index"] - other["index"]) < horizon
            for other in selected
        ):
            continue

        selected.append(row)

        if len(selected) == 6:
            break

    for row in selected:
        row.pop("distance")
        row.pop("index")

    return selected


def sector_propagation(shock):
    groups = {}

    for symbol, sector in UNIVERSE.items():

        if symbol == "^NSEI":
            continue

        try:
            _, stock, market = aligned(symbol)

            beta = sensitivity(
                stock[-252:], market[-252:]
            )

            groups.setdefault(sector, []).append(beta)

        except (HTTPException, OSError, ValueError, TypeError, sqlite3.Error) as exc:
            logging.getLogger(__name__).warning("Skipping unavailable history for %s: %s", symbol, type(exc).__name__)

    output = []

    for sector, betas in groups.items():

        beta = float(np.median(betas))

        impact = float(
            np.expm1(
                beta * np.log1p(shock / 100)
            ) * 100
        )

        output.append({
            "sector": sector,
            "companies": len(betas),
            "median_beta": round(beta, 3),
            "estimated_impact_pct": round(impact, 3)
        })

    return sorted(
        output,
        key=lambda row: row["estimated_impact_pct"]
    )


def save_audit(result):
    path = ROOT / "data" / "shocklab_v17.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(
        result,
        ensure_ascii=False,
        sort_keys=True,
        default=str
    )

    audit_id = hashlib.sha256(
        payload.encode("utf-8")
    ).hexdigest()[:24]

    with sqlite3.connect(path) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS shock_audits (
                id TEXT PRIMARY KEY,
                created_at TEXT,
                result TEXT
            )
        """)

        conn.execute(
            "INSERT OR REPLACE INTO shock_audits VALUES (?, ?, ?)",
            (
                audit_id,
                datetime.now(UTC).isoformat(),
                payload
            )
        )

    result["audit_id"] = audit_id

    return result


@router.post("/analyse")
def analyse(body: Shock):

    symbol = body.symbol.upper()

    if symbol not in UNIVERSE or symbol == "^NSEI":
        raise HTTPException(404, "Unknown company")

    original = forecast_snapshot(symbol)
    security = inspect(body.text)

    result = {
        "symbol": symbol,
        "event_category": category(body.text),
        "security": security,
        "forecast_before": original,
        "forecast_after": original,
        "forecast_changed": False,
        "market_shock_pct": body.market_shock_pct,
        "timestamp": datetime.now(UTC).isoformat(),
        "paper_only": True
    }

    if security.get("status") != "pending_verification":

        result.update({
            "status": "blocked",
            "reason": "Event failed or could not complete security screening"
        })

        return save_audit(result)

    try:
        auth = authentication(
            symbol,
            body.text,
            body.source_url
        )
    except Exception:
        auth = {
            "status": "verification_unavailable",
            "event_content_verified": False
        }

    result["authentication"] = auth

    try:
        dates, stock, market = aligned(symbol)
    except ValueError:
        raise HTTPException(503, "Aligned market history unavailable") from None

    result.update({
        "status": "scenario_completed",
        "scenario": scenario(
            stock, market,
            body.market_shock_pct,
            body.horizon
        ),
        "historical_matches": historical_matches(
            dates, stock, market,
            body.market_shock_pct,
            body.horizon
        ),
        "sector_impacts": sector_propagation(
            body.market_shock_pct
        ),
        "source": "Yahoo Finance adjusted historical prices",
        "data_as_of": date_label(dates[-1]),
        "limitations": [
            "Market shock magnitude is user supplied.",
            "Scenario probabilities are not calibrated production forecasts.",
            "Historical return matches do not establish similar event causes.",
            "Sector estimates represent common market exposure, not causal contagion.",
            "Scenario intervals exclude parameter and structural model uncertainty.",
            "Quotation verification does not authenticate publication date or company identity.",
            "Production forecasts remain unchanged.",
            "Educational paper research only."
        ]
    })

    return save_audit(result)


@router.get("/self-test")
def self_test():

    rng = np.random.default_rng(42)

    market = rng.normal(0, 0.01, 300)
    stock = 1.5 * market

    result = scenario(stock, market, -5, 5)

    tests = {
        "beta_recovery": abs(result["beta"] - 1.5) < 0.001,
        "negative_shock": result["estimated_return_pct"] < 0,
        "positive_shock": scenario(stock, market, 5, 5)["estimated_return_pct"] > 0,
        "interval_order": result["lower_90_pct"] <= result["estimated_return_pct"] <= result["upper_90_pct"],
        "probability_bounds": 0 <= result["scenario_probability_outperform"] <= 1,
        "spoofed_domain_rejected": not authentication(
            "HDFCBANK.NS",
            "test event",
            "https://nseindia.com.evil.example/report.pdf"
        )["official_host"],
        "insecure_source_rejected": not authentication(
            "HDFCBANK.NS",
            "test event",
            "http://www.nseindia.com/report.pdf"
        )["official_host"]
    }

    return {
        "passed": sum(bool(x) for x in tests.values()),
        "total": len(tests),
        "tests": {k: bool(v) for k, v in tests.items()},
        "independent_validation": False
    }
