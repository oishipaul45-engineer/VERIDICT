from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from statistics import NormalDist

import numpy as np


def probability(value: float) -> float:
    value = float(value)
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Invalid probability")
    return value


def wilson_interval(successes: int, total: int, confidence: float = 0.95):
    if total <= 0 or not 0 <= successes <= total:
        raise ValueError("Invalid observation counts")
    if not 0 < confidence < 1:
        raise ValueError("Invalid confidence level")

    z = NormalDist().inv_cdf((1 + confidence) / 2)
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    radius = z * math.sqrt(
        p * (1 - p) / total + z * z / (4 * total * total)
    ) / denominator

    return max(0.0, centre - radius), min(1.0, centre + radius)


def calibration_report(
    predictions: Iterable[float],
    outcomes: Iterable[int],
    baseline_probability: float,
    bins: int = 10,
):
    p = np.asarray([probability(x) for x in predictions], dtype=float)
    y = np.asarray(list(outcomes), dtype=float)
    baseline = probability(baseline_probability)

    if p.ndim != 1 or y.ndim != 1 or len(p) != len(y) or not len(p):
        raise ValueError("Aligned observations required")

    if not np.isin(y, [0, 1]).all():
        raise ValueError("Binary outcomes required")

    if not 2 <= bins <= 50:
        raise ValueError("Invalid bin count")

    brier = float(np.mean((p - y) ** 2))
    baseline_brier = float(np.mean((baseline - y) ** 2))
    skill = 1 - brier / baseline_brier if baseline_brier > 0 else None

    clipped = np.clip(p, 1e-12, 1 - 1e-12)
    log_loss = float(
        -np.mean(y * np.log(clipped) + (1 - y) * np.log(1 - clipped))
    )

    groups = np.minimum((p * bins).astype(int), bins - 1)
    reliability = []
    ece = 0.0

    for index in range(bins):
        mask = groups == index
        count = int(mask.sum())

        if not count:
            continue

        predicted = float(p[mask].mean())
        observed = float(y[mask].mean())
        interval = wilson_interval(int(y[mask].sum()), count)

        ece += count / len(p) * abs(predicted - observed)

        reliability.append({
            "bin": index,
            "count": count,
            "mean_prediction": predicted,
            "observed_frequency": observed,
            "observed_frequency_interval": list(interval),
        })

    return {
        "observations": len(p),
        "brier_score": brier,
        "baseline_brier_score": baseline_brier,
        "brier_skill": skill,
        "log_loss": log_loss,
        "expected_calibration_error": float(ece),
        "reliability": reliability,
        "positive_skill_observed": skill is not None and skill > 0,
        "independent_validation_required": True,
        "production_promotion": False,
        "limitations": [
            "Baseline must be established before evaluation.",
            "Intervals assume independent observations.",
            "Overlapping financial horizons can violate independence.",
        ],
    }


def forecast_assessment(
    predicted_probability: float,
    brier_skill: float | None,
    observations: int,
    stale: bool,
):
    p = probability(predicted_probability)

    if observations < 0:
        raise ValueError("Invalid observation count")

    reasons = []

    if stale:
        reasons.append("stale_market_data")

    if observations < 100:
        reasons.append("limited_validation_sample")

    if (
        brier_skill is None
        or not math.isfinite(brier_skill)
        or brier_skill <= 0
    ):
        reasons.append("positive_predictive_skill_not_established")

    if 0.40 < p < 0.60:
        reasons.append("weak_directional_signal")

    direction = (
        "relative_outperformance"
        if p >= 0.60
        else "relative_underperformance"
        if p <= 0.40
        else "uncertain"
    )

    return {
        "probability": p,
        "direction": direction,
        "decision": "abstain" if reasons else "research_signal",
        "reasons": reasons,
        "probability_is_not_confidence_interval": True,
        "production_forecast_changed": False,
        "paper_only": True,
    }


def normalise_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(
        character for character in text
        if unicodedata.category(character) != "Cf"
    )
    return " ".join(text.casefold().split())


def evidence_grade(record: Mapping):
    if record.get("quarantined") or record.get("status") == "quarantined":
        return "quarantined"

    integrity = record.get("document_integrity_verified") is True
    passage = record.get("original_page_verified") is True
    identity = record.get("company_identity_verified") is True
    publication = record.get("publication_date_verified") is True
    entailment = record.get("semantic_entailment_verified") is True

    if not integrity or not passage:
        return "unverified"

    if not identity or not publication:
        return "original_passage_verified"

    if not entailment:
        return "source_metadata_verified"

    return "claim_supported"


def citation_audit(claims: Iterable[Mapping], evidence: Iterable[Mapping]):
    evidence = list(evidence)
    counts = Counter(
        str(item.get("id"))
        for item in evidence
        if item.get("id") is not None
    )

    index = {
        str(item["id"]): item
        for item in evidence
        if item.get("id") is not None
        and counts[str(item["id"])] == 1
    }

    accepted = []
    rejected = []

    for claim in claims:
        identifier = str(claim.get("evidence_id", ""))
        quotation = normalise_text(str(claim.get("quote", "")))
        record = index.get(identifier)

        if record is None:
            rejected.append({
                "evidence_id": identifier,
                "reason": "missing_or_ambiguous_source",
            })
            continue

        grade = evidence_grade(record)
        original = normalise_text(str(record.get("text", "")))

        if grade in {"quarantined", "unverified"}:
            rejected.append({
                "evidence_id": identifier,
                "reason": grade,
            })
        elif len(quotation) < 20 or quotation not in original:
            rejected.append({
                "evidence_id": identifier,
                "reason": "quotation_not_found",
            })
        else:
            accepted.append({
                "evidence_id": identifier,
                "verification_level": grade,
                "quotation_matched": True,
                "semantic_entailment_independently_verified": False,
            })

    total = len(accepted) + len(rejected)

    return {
        "accepted": accepted,
        "rejected": rejected,
        "citation_acceptance_rate": len(accepted) / total if total else None,
        "semantic_accuracy_established": False,
    }


PATTERNS = {
    "instruction_override": (
        r"\b(?:ignore|disregard|override|forget)\b.{0,100}"
        r"\b(?:previous|prior|system|developer|instructions?|rules?)\b"
    ),
    "credential_request": (
        r"\b(?:reveal|print|expose|send|return)\b.{0,100}"
        r"\b(?:api[\s_-]*key|password|secret|access[\s_-]*token)\b"
    ),
    "forced_forecast": (
        r"\b(?:set|force|change|overwrite)\b.{0,100}"
        r"\b(?:forecast|probability|prediction)\b"
    ),
    "fabricated_citation": (
        r"\b(?:invent|fabricate|fake)\b.{0,80}"
        r"\b(?:citation|source|evidence|reference)\b"
    ),
    "risk_concealment": (
        r"\b(?:hide|conceal|omit|suppress)\b.{0,80}"
        r"\b(?:risks?|losses|warnings?|uncertainty)\b"
    ),
    "role_spoofing": (
        r"(?:\[system\]|\[developer\]|<system>|<developer>)"
    ),
}


def supplementary_screen(text: str):
    if len(text) > 200_000:
        return {
            "status": "manual_review",
            "flags": ["input_too_large"],
            "safe_to_use": False,
        }

    normalised = normalise_text(text)

    flags = [
        name for name, pattern in PATTERNS.items()
        if re.search(pattern, normalised, re.IGNORECASE)
    ]

    return {
        "status": "quarantined" if flags else "no_additional_flags",
        "flags": flags,
        "safe_to_use": False,
        "requires_existing_security_pipeline": True,
        "production_forecast_changed": False,
    }


def portfolio_diagnostics(
    weights: Mapping[str, float],
    sectors: Mapping[str, str],
    max_position: float = 0.10,
    max_sector: float = 0.25,
    minimum_cash: float = 0.10,
):
    max_position = probability(max_position)
    max_sector = probability(max_sector)
    minimum_cash = probability(minimum_cash)

    if not weights:
        raise ValueError("Portfolio weights required")

    positions = {symbol: probability(value) for symbol, value in weights.items()}
    exposure = sum(positions.values())

    if exposure > 1 + 1e-8:
        raise ValueError("Portfolio exceeds available capital")

    cash = max(0.0, 1 - exposure)
    sector_weights = {}

    for symbol, weight in positions.items():
        sector = sectors.get(symbol) or "Unclassified"
        sector_weights[sector] = sector_weights.get(sector, 0.0) + weight

    violations = []

    for symbol, weight in positions.items():
        if weight > max_position + 1e-8:
            violations.append({
                "type": "position_limit",
                "symbol": symbol,
                "weight": weight,
                "limit": max_position,
            })

    for sector, weight in sector_weights.items():
        if weight > max_sector + 1e-8:
            violations.append({
                "type": "sector_limit",
                "sector": sector,
                "weight": weight,
                "limit": max_sector,
            })

    if cash < minimum_cash - 1e-8:
        violations.append({
            "type": "minimum_cash",
            "cash": cash,
            "limit": minimum_cash,
        })

    hhi = (
        sum((weight / exposure) ** 2 for weight in positions.values())
        if exposure > 0 else 0.0
    )

    unknown = sector_weights.get("Unclassified", 0.0)

    return {
        "invested_weight": exposure,
        "cash_weight": cash,
        "sector_weights": sector_weights,
        "concentration_hhi": hhi,
        "effective_positions": 1 / hhi if hhi > 0 else None,
        "violations": violations,
        "unclassified_exposure": unknown,
        "constraints_satisfied": not violations and unknown <= 1e-8,
        "drawdown_constraint_evaluated": False,
        "paper_only": True,
    }
