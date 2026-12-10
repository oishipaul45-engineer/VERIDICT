import math

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.research_quality import (
    calibration_report,
    citation_audit,
    evidence_grade,
    forecast_assessment,
    portfolio_diagnostics,
    supplementary_screen,
)

router = APIRouter(
    prefix="/api/research-quality",
    tags=["Research Quality"],
)


def enrich_forecast(result: dict) -> dict:
    output = dict(result)

    p = result.get("probability")
    if p is None:
        p = result.get("probability_outperformance")

    skill = result.get("brier_skill")
    observations = result.get("historical_windows")
    stale = result.get("stale")

    if not isinstance(p, (int, float)):
        output["research_assessment"] = {
            "decision": "unavailable",
            "reason": "probability_unavailable",
        }
        return output

    if not math.isfinite(p) or not 0 <= p <= 1:
        output["research_assessment"] = {
            "decision": "unavailable",
            "reason": "invalid_probability",
        }
        return output

    if not isinstance(skill, (int, float)):
        skill = None

    if not isinstance(observations, int) or observations < 0:
        observations = 0

    output["research_assessment"] = forecast_assessment(
        p, skill, observations, stale is not False
    )

    return output


def enrich_evidence(records: list) -> list:
    return [
        {**record, "verification_level": evidence_grade(record)}
        for record in records
        if isinstance(record, dict)
    ]


class CalibrationInput(BaseModel):
    predictions: list[float] = Field(min_length=1, max_length=10000)
    outcomes: list[int] = Field(min_length=1, max_length=10000)
    baseline_probability: float = Field(ge=0, le=1)
    bins: int = Field(default=10, ge=2, le=50)


class PortfolioInput(BaseModel):
    weights: dict[str, float] = Field(min_length=1, max_length=500)
    sectors: dict[str, str] = Field(max_length=500)
    max_position: float = Field(default=0.10, ge=0, le=1)
    max_sector: float = Field(default=0.25, ge=0, le=1)
    minimum_cash: float = Field(default=0.10, ge=0, le=1)


class ScreeningInput(BaseModel):
    text: str = Field(min_length=1, max_length=200000)


@router.get("/status")
def status():
    return {
        "status": "available",
        "capabilities": [
            "forecast_assessment",
            "calibration",
            "evidence_grading",
            "portfolio_diagnostics",
            "supplementary_screening",
        ],
        "production_forecast_changed": False,
        "paper_only": True,
    }


@router.post("/calibration")
def calibration(body: CalibrationInput):
    try:
        return calibration_report(
            body.predictions,
            body.outcomes,
            body.baseline_probability,
            body.bins,
        )
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="Invalid calibration observations",
        ) from None


@router.post("/portfolio")
def portfolio(body: PortfolioInput):
    try:
        return portfolio_diagnostics(
            body.weights,
            body.sectors,
            body.max_position,
            body.max_sector,
            body.minimum_cash,
        )
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="Invalid portfolio allocation",
        ) from None


@router.post("/screen")
def screen(body: ScreeningInput):
    return supplementary_screen(body.text)


def audit_tribunal_claims(claims, verified_records):
    return citation_audit(claims, verified_records)
