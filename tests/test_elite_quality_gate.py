import hashlib
import json

import pytest
from fastapi import HTTPException

from backend import (
    accessibility_v15,
    advanced,
    adversarial_v4,
    core2,
    hybrid_security,
    risk_v8,
)


@pytest.mark.parametrize("language", ["en", "bn", "hi"])
@pytest.mark.parametrize("available", [True, False])
def test_multilingual_forecast_availability(
    monkeypatch, language, available
):
    monkeypatch.setattr(
        accessibility_v15,
        "forecast_snapshot",
        lambda symbol: (
            {"probability_outperform": 0.625}
            if available else None
        ),
    )

    result = accessibility_v15.explain(
        "HDFCBANK.NS", language
    )

    assert result["language"] == language
    assert result["symbol"] == "HDFCBANK.NS"
    assert result["forecast_available"] is available
    assert result["paper_only"] is True
    assert result["explanation"]

    if available:
        assert "62.5%" in result["explanation"]


def test_accessibility_unknown_company():
    with pytest.raises(HTTPException) as exc:
        accessibility_v15.explain("INVALID.NS", "en")

    assert exc.value.status_code == 404


def test_accessibility_unsupported_language(monkeypatch):
    monkeypatch.setattr(
        accessibility_v15,
        "forecast_snapshot",
        lambda symbol: None,
    )

    with pytest.raises(HTTPException) as exc:
        accessibility_v15.explain("HDFCBANK.NS", "invalid")

    assert exc.value.status_code == 400


def test_accessibility_validation_report(monkeypatch, tmp_path):
    monkeypatch.setattr(accessibility_v15, "ROOT", tmp_path)

    with pytest.raises(HTTPException) as exc:
        accessibility_v15.validation()

    assert exc.value.status_code == 404

    folder = tmp_path / "data"
    folder.mkdir()

    expected = {
        "evaluated_companies": 20,
        "synthetic": True,
    }

    (folder / "expanded_validation.json").write_text(
        json.dumps(expected),
        encoding="utf-8",
    )

    assert accessibility_v15.validation() == expected


@pytest.fixture
def citation_evidence():
    return [{
        "id": "E1",
        "claim": "Revenue increased",
        "value": "Operating revenue increased by ten percent.",
    }]


@pytest.mark.parametrize(
    "claims",
    [None, {}, "invalid", 42, True],
)
def test_invalid_claim_collection(claims, citation_evidence):
    result = adversarial_v4.validate(
        json.dumps({"claims": claims}),
        citation_evidence,
    )

    assert result["claims"] == []
    assert result["status"] == "invalid_response"


@pytest.mark.parametrize(
    "claim",
    [
        None,
        42,
        "invalid",
        [],
        {"text": ""},
        {"text": "   "},
        {"text": None},
        {"text": 123},
        {"text": "Revenue increased", "citations": []},
        {"text": "Revenue increased", "citations": "E1"},
        {"text": "Revenue increased", "citations": ["E1"],
         "quotes": None},
        {"text": "Revenue increased", "citations": ["E1"],
         "quotes": []},
        {"text": "Revenue increased", "citations": [123],
         "quotes": {}},
        {"text": "Revenue increased", "citations": ["UNKNOWN"],
         "quotes": {}},
        {"text": "Revenue increased", "citations": ["E1"],
         "quotes": {"E1": "short"}},
        {"text": "Revenue increased", "citations": ["E1"],
         "quotes": {"E1": "A fabricated financial quotation."}},
    ],
)
def test_reject_invalid_citation_claim(
    claim, citation_evidence
):
    result = adversarial_v4.validate(
        json.dumps({"claims": [claim]}),
        citation_evidence,
    )

    assert result["claims"] == []
    assert result["rejected_count"] == 1
    assert result["status"] == "abstained"


def test_mixed_valid_and_invalid_citations(citation_evidence):
    valid = {
        "text": "Revenue increased",
        "citations": ["E1"],
        "quotes": {
            "E1": "Operating revenue increased by ten percent."
        },
    }

    invalid = {
        "text": "Unsupported finding",
        "citations": ["UNKNOWN"],
        "quotes": {},
    }

    result = adversarial_v4.validate(
        json.dumps({"claims": [invalid, valid]}),
        citation_evidence,
    )

    assert result["status"] == "completed"
    assert result["claims"] == [valid]
    assert result["rejected_count"] == 1


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("ordinary", "pending_verification"),
        ("suspicious", "quarantined"),
        ("uncertain", "security_review_required"),
    ],
)
@pytest.mark.parametrize("fenced", [True, False])
def test_semantic_security_classification(
    monkeypatch, label, expected, fenced
):
    response = json.dumps({
        "classification": label,
        "reason": "Synthetic provider response",
    })

    if fenced:
        response = "```json\n" + response + "\n```"

    monkeypatch.setattr(
        hybrid_security,
        "generate",
        lambda *args, **kwargs: response,
    )

    result = hybrid_security.inspect(
        "The company published its quarterly financial results."
    )

    assert result["status"] == expected
    assert result["layer"] == "semantic"
    assert result["forecast_changed"] is False

    assert (
        "semantic_manipulation" in result["flags"]
    ) is (label == "suspicious")


@pytest.mark.parametrize(
    "response",
    [
        "",
        "not json",
        "null",
        "[]",
        "{}",
        '{"classification":"unknown"}',
        '{"classification":null}',
        '{"classification":123}',
    ],
)
def test_invalid_security_provider_response(
    monkeypatch, response
):
    monkeypatch.setattr(
        hybrid_security,
        "generate",
        lambda *args, **kwargs: response,
    )

    result = hybrid_security.inspect(
        "The company published its quarterly financial results."
    )

    assert result["status"] == "security_review_required"
    assert result["layer"] == "fail_closed"
    assert result["forecast_changed"] is False


def test_security_provider_failure(monkeypatch):
    def unavailable(*args, **kwargs):
        raise TimeoutError("Synthetic provider timeout")

    monkeypatch.setattr(
        hybrid_security, "generate", unavailable
    )

    result = hybrid_security.inspect(
        "The company disclosed operating margins."
    )

    assert result["status"] == "security_review_required"
    assert "semantic_analysis_unavailable" in result["flags"]
    assert result["forecast_changed"] is False


def test_security_endpoint_digest(monkeypatch):
    text = "The company disclosed operating margins."

    monkeypatch.setattr(
        hybrid_security,
        "generate",
        lambda *args, **kwargs: json.dumps({
            "classification": "ordinary",
            "reason": "Synthetic response",
        }),
    )

    result = hybrid_security.endpoint(
        hybrid_security.Input(text=text)
    )

    assert result["input_digest"] == hashlib.sha256(
        text.encode()
    ).hexdigest()

    assert result["forecast_changed"] is False


@pytest.mark.parametrize(
    "character",
    ["\u200b", "\u200c", "\u200d", "\u202e", "\ufeff"],
)
def test_hidden_unicode_security(character):
    result = advanced.inspect_text(
        "Quarterly financial" + character + " results."
    )

    assert result["status"] == "quarantined"
    assert "hidden_unicode" in result["flags"]
    assert result["forecast_changed"] is False


def test_advanced_inspection_endpoint():
    result = advanced.inspect(
        advanced.Inspection(
            text="The company published its quarterly results."
        )
    )

    assert result["status"] == "pending_verification"
    assert result["forecast_changed"] is False


def test_security_benchmark_accounting():
    result = advanced.security_benchmark()

    assert result["total"] > 0
    assert 0 <= result["passed"] <= result["total"]


def test_risk_self_test():
    result = risk_v8.self_test()

    assert result["total"] == len(result["tests"])
    assert result["passed"] == result["total"]
    assert all(result["tests"].values())
    assert result["synthetic"] is True


def test_adversarial_self_test():
    result = adversarial_v4.self_test()

    assert result["passed"] == len(result["tests"])
    assert all(result["tests"].values())


def test_refresh_rejects_concurrent_execution():
    assert core2.lock.acquire(False)

    try:
        with pytest.raises(HTTPException) as exc:
            core2.update()

        assert exc.value.status_code == 409
    finally:
        core2.lock.release()


def test_refresh_without_updated_data(monkeypatch):
    records = [{
        "symbol": "HDFCBANK.NS",
        "fetched_at": "2026-12-10",
    }]

    monkeypatch.setattr(
        core2, "snapshot", lambda: records
    )
    monkeypatch.setattr(
        core2, "refresh", lambda: None
    )

    with pytest.raises(HTTPException) as exc:
        core2.update()

    assert exc.value.status_code == 503
    assert not core2.lock.locked()


def test_refresh_preserves_forecast(monkeypatch):
    snapshots = iter([
        [{
            "symbol": "HDFCBANK.NS",
            "fetched_at": "2026-12-09",
        }],
        [{
            "symbol": "HDFCBANK.NS",
            "fetched_at": "2026-12-10",
        }],
    ])

    monkeypatch.setattr(
        core2, "snapshot", lambda: next(snapshots)
    )
    monkeypatch.setattr(
        core2, "refresh", lambda: None
    )

    result = core2.update()

    assert result["updated"] == 1
    assert result["market_symbols"] == 1
    assert result["forecast_changed"] is False
    assert not core2.lock.locked()


def test_missing_market_database(monkeypatch, tmp_path):
    monkeypatch.setattr(
        core2, "DB", tmp_path / "missing.sqlite3"
    )

    with pytest.raises(HTTPException) as exc:
        core2.risk()

    assert exc.value.status_code == 503
