import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.market import UNIVERSE
from backend.security_v20 import Event, inspect_event
from backend.shocklab_v17 import aligned, scenario

router = APIRouter(prefix="/api/forecast-v21")

ROOT = Path(__file__).resolve().parents[1]


def load_report():
    return json.loads(
        (ROOT / "data" / "forecasts.json").read_text(
            encoding="utf-8-sig"
        )
    )


def date_label(value):
    return datetime.fromtimestamp(
        int(value), UTC
    ).strftime("%Y-%m-%d")


def probability(value):
    value = float(value)

    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Invalid forecast probability")

    return value


def brier_skill(model, baseline):
    try:
        model, baseline = float(model), float(baseline)
    except (TypeError, ValueError, OverflowError):
        return None
    if not (math.isfinite(model) and math.isfinite(baseline)
            and 0 <= model <= 1 and 0 < baseline <= 1):
        return None

    return 1 - model / baseline


def decision(p, skill, stale):

    if stale:
        return "abstain_stale_data"

    if skill is None or skill <= 0:
        return "abstain_unproven_model"

    if 0.40 < p < 0.60:
        return "abstain_weak_signal"

    return (
        "outperformance_signal"
        if p >= 0.60
        else "underperformance_signal"
    )


def historical_context(stock, market):

    relative = stock - market

    result = []

    for window in (5, 20, 60, 120):

        if len(relative) < window:
            continue

        sr = np.expm1(stock[-window:].sum()) * 100
        mr = np.expm1(market[-window:].sum()) * 100

        result.append({
            "sessions": window,
            "company_return_pct": round(float(sr), 3),
            "market_return_pct": round(float(mr), 3),
            "relative_return_pct": round(
                float(np.expm1(relative[-window:].sum()) * 100),
                3
            )
        })

    return result


def historical_base_rate(stock, market, horizon=20):

    relative = stock - market

    outcomes = []

    outcomes.extend(
        int(relative[start:start + horizon].sum() > 0)
        for start in range(len(relative) % horizon, len(relative) - horizon + 1, horizon)
    )

    n = len(outcomes)

    if not n:
        return None

    p = sum(outcomes) / n

    # Wilson interval: historical proportion uncertainty.
    z = 1.96

    denominator = 1 + z*z/n

    center = (p + z*z/(2*n)) / denominator

    margin = (
        z * math.sqrt(
            p*(1-p)/n + z*z/(4*n*n)
        ) / denominator
    )

    return {
        "observations": n,
        "historical_outperformance_rate": round(p, 4),
        "lower_95": round(max(0, center-margin), 4),
        "upper_95": round(min(1, center+margin), 4),
        "horizon_sessions": horizon,
        "method": "Non-overlapping historical return windows",
        "forecast_confidence_interval": False
    }


@router.get("/explain/{symbol}")
def explain(symbol: str):

    symbol = symbol.upper()

    if symbol not in UNIVERSE or symbol == "^NSEI":
        raise HTTPException(404, "Unknown company")

    try:
        report = load_report()
    except (OSError, ValueError):
        raise HTTPException(503, "Production forecast artifact unavailable or invalid") from None

    row = next(
        (
            r for r in report.get("forecasts", [])
            if r.get("symbol") == symbol
        ),
        None
    )

    if row is None:

        return {
            "symbol": symbol,
            "status": "forecast_unavailable",
            "decision": "abstain_no_production_forecast",
            "paper_only": True
        }

    try:
        p = probability(row["probability_outperform"])
        horizon = int(row.get("horizon_sessions", 20))
        if not 1 <= horizon <= 504:
            raise ValueError("Invalid forecast horizon")
    except (KeyError, TypeError, ValueError, OverflowError):
        raise HTTPException(503, "Production forecast data is invalid") from None

    model_brier = report.get("brier")
    baseline_brier = report.get("baseline_brier")

    skill = None

    if model_brier is not None and baseline_brier is not None:
        skill = brier_skill(model_brier, baseline_brier)
    if skill is None:
        model_brier = baseline_brier = None

    try:
        dates, stock, market = aligned(symbol)
        if not len(dates) or not len(stock) or not len(market):
            raise ValueError("No aligned market observations")
    except (HTTPException, ValueError, IndexError):
        raise HTTPException(503, "Forecast assessment unavailable: missing aligned market data") from None

    latest = date_label(dates[-1])

    as_of = row.get("as_of")

    stale = True
    age = None

    try:

        if isinstance(as_of, (int, float)):
            forecast_date = date_label(as_of)
        else:
            forecast_date = str(as_of)[:10]

        age = (
            datetime.now(UTC).date()
            - datetime.fromisoformat(forecast_date).date()
        ).days

        stale = age > 7 or age < 0 or forecast_date < latest

    except (ValueError, TypeError, OverflowError, OSError):
        # Invalid timestamps remain stale and do not become trusted data.
        stale = True

    context = historical_context(stock, market)

    return {
        "symbol": symbol,
        "status": "available",
        "production_probability": p,
        "horizon_sessions": horizon,
        "forecast_as_of": as_of,
        "market_data_as_of": latest,
        "forecast_age_days": age,
        "stale": stale,
        "decision": decision(p, skill, stale),
        "probability_interpretation": (
            "Estimated probability that the company's return exceeds the Nifty 50 "
            "over the stated number of trading sessions, not an expected return or guarantee."
        ),
        "validation_interpretation": (
            "Brier score is mean squared probability error (lower is better); "
            "Brier skill compares that score with the stated baseline (positive is better)."
        ),
        "signal_distance_from_neutral_pct": round(
            abs(p - 0.5) * 100, 2
        ),
        "model_validation": {
            "model_brier": model_brier,
            "baseline_brier": baseline_brier,
            "brier_skill": skill,
            "test_accuracy": report.get("accuracy"),
            "test_rows": report.get("test_rows"),
            "model": report.get("model")
        },
        "challenger_benchmark": challenger_benchmark(),
        "historical_context": context,
        "historical_base_rate": historical_base_rate(
            stock, market, horizon
        ),
        "neutral_market_scenario": scenario(
            stock, market, 0, horizon
        ),
        "sources": [
            row.get("source"),
            row.get("benchmark_source")
        ],
        "limitations": [
            "The production model uses historical price-derived features.",
            "Historical return context is not a feature attribution analysis.",
            "The abstention threshold is a conservative heuristic, not independently calibrated.",
            "Historical frequency intervals are not confidence intervals for the production prediction.",
            "Reported validation metrics belong to the existing production model.",
            "The neutral market scenario is conditional, not an unconditional prediction.",
            "No production model or probability has been modified.",
            "Educational paper research only."
        ],
        "paper_only": True
    }



class Reassessment(BaseModel):

    symbol: str

    text: str = Field(
        min_length=5, max_length=12000
    )

    source_url: str = Field(
        default="", max_length=2000
    )

    market_shock_pct: float = Field(
        default=-2, ge=-20, le=20
    )


@router.post("/reassess")
def reassess(body: Reassessment):

    original = explain(body.symbol)

    if original["status"] != "available":
        return original

    security = inspect_event(Event(
        symbol=body.symbol,
        text=body.text,
        source_url=body.source_url
    ))

    p = original["production_probability"]

    result = {
        "symbol": original["symbol"],
        "production_probability_before": p,
        "production_probability_after": p,
        "forecast_changed": False,
        "security": security,
        "paper_only": True
    }

    if security["decision"] != "original_passage_verified":

        result.update({
            "status": "reassessment_withheld",
            "reason": "Original official passage could not be verified."
        })

        return result

    _, stock, market = aligned(original["symbol"])

    horizon = original["horizon_sessions"]

    neutral = scenario(
        stock, market, 0, horizon
    )

    shocked = scenario(
        stock, market,
        body.market_shock_pct,
        horizon
    )

    result.update({
        "status": "verified_passage_scenario_completed",
        "neutral_scenario": neutral,
        "event_scenario": shocked,
        "scenario_probability_change_pp": round(
            (
                shocked["scenario_probability_outperform"]
                - neutral["scenario_probability_outperform"]
            ) * 100,
            3
        ),
        "market_shock_pct": body.market_shock_pct,
        "limitations": [
            "The original document passage was verified.",
            "Publication date and company identity require separate authentication.",
            "Market shock magnitude is user supplied.",
            "Scenario probability is not a recalibrated production forecast.",
            "The event does not automatically establish a causal price impact."
        ]
    })

    return result


@router.get("/self-test")
def self_test():

    stock = np.full(240, 0.002)
    market = np.full(240, 0.001)

    base = historical_base_rate(
        stock, market, 20
    )

    tests = {
        "positive_brier_skill":
            brier_skill(0.20, 0.25) > 0,

        "negative_brier_skill":
            brier_skill(0.27, 0.25) < 0,

        "weak_signal_abstention":
            decision(0.53, 0.05, False)
            == "abstain_weak_signal",

        "stale_forecast_abstention":
            decision(0.80, 0.05, True)
            == "abstain_stale_data",

        "unproven_model_abstention":
            decision(0.80, -0.05, False)
            == "abstain_unproven_model",

        "positive_signal":
            decision(0.70, 0.05, False)
            == "outperformance_signal",

        "negative_signal":
            decision(0.30, 0.05, False)
            == "underperformance_signal",

        "historical_window_count":
            base["observations"] == 12,

        "historical_frequency":
            base["historical_outperformance_rate"] == 1,

        "interval_bounds":
            0 <= base["lower_95"] <= base["upper_95"] <= 1
    }

    tests = {
        key: bool(value)
        for key, value in tests.items()
    }

    return {
        "passed": sum(tests.values()),
        "total": len(tests),
        "tests": tests,
        "independent_validation": False
    }


def challenger_benchmark():
    """Read-only research artifact, never used as production model weights."""
    path = ROOT / 'data' / 'challenger_validation.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError('Invalid benchmark')
        if data.get('production_promoted') is not False:
            raise ValueError('Unverified challenger promotion status')
        return {
            'status': 'evaluated',
            'candidate_passed_baseline_gate': bool(data.get('candidate_passed_baseline_gate', False)),
            'production_promoted': False,
            'mean_accuracy': data.get('mean_accuracy'),
            'mean_auc': data.get('mean_auc'),
            'mean_model_brier': data.get('mean_model_brier'),
            'mean_baseline_brier': data.get('mean_baseline_brier'),
            'mean_brier_skill': data.get('mean_brier_skill'),
            'folds': data.get('folds', []),
            'limitations': data.get('limitations', []),
        }
    except (OSError, ValueError, TypeError):
        return {
            'status': 'unavailable',
            'production_promoted': False,
            'limitation': 'Challenger evaluation artifact is not available on this instance.',
        }


@router.get('/challenger-validation')
def challenger_validation():
    return challenger_benchmark()


