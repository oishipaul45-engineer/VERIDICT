import json
import sqlite3
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend import evidence_v162, forecast_v21, hybrid_security, security_v20
from backend.main import app
from backend.shocklab_v17 import scenario


def test_security_audit_persists_to_isolated_database(tmp_path, monkeypatch):
    monkeypatch.setattr(security_v20, "ROOT", tmp_path)
    result = security_v20.audit({"decision": "unverified_event"})
    with sqlite3.connect(tmp_path / "data" / "security_v20.sqlite3") as conn:
        row = conn.execute("SELECT result FROM audits WHERE id=?", (result["audit_id"],)).fetchone()
    assert json.loads(row[0])["decision"] == "unverified_event"
    assert "timestamp" in json.loads(row[0])


def test_security_service_failure_fails_closed(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("provider unavailable")
    monkeypatch.setattr(hybrid_security, "generate", fail)
    result = hybrid_security.inspect("Quarterly revenue increased by five percent.")
    assert result["status"] == "security_review_required"
    assert result["layer"] == "fail_closed"


def test_valid_and_invalid_citations(monkeypatch):
    row = {"id": "p1", "text": "Revenue increased during the financial quarter.",
           "sha256": "a" * 64, "source_url": "https://www.rbi.org.in/a.pdf"}
    monkeypatch.setattr(security_v20, "collect_verified", lambda *args, **kwargs: [row])
    monkeypatch.setattr(security_v20, "document_check", lambda sha: {"usable": True})
    monkeypatch.setattr(security_v20, "audit", lambda payload: payload)
    genuine = security_v20.Citation(symbol="HDFCBANK.NS", evidence_id="p1", quotation=row["text"])
    fake = security_v20.Citation(symbol="HDFCBANK.NS", evidence_id="p1", quotation="Revenue declined during the financial quarter.")
    assert security_v20.citation(genuine)["status"] == "verified_passage"
    assert security_v20.citation(fake)["status"] == "rejected"


def test_missing_forecast_abstains(monkeypatch):
    monkeypatch.setattr(forecast_v21, "load_report", lambda: {"forecasts": []})
    assert forecast_v21.explain("HDFCBANK.NS")["decision"] == "abstain_no_production_forecast"


def test_forecast_explanation_marks_old_prediction_stale(monkeypatch):
    as_of = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
    monkeypatch.setattr(forecast_v21, "load_report", lambda: {
        "forecasts": [{"symbol": "HDFCBANK.NS", "probability_outperform": 0.7,
                       "as_of": as_of, "horizon_sessions": 20}],
        "brier": 0.2, "baseline_brier": 0.25})
    dates = [int(datetime.now(timezone.utc).timestamp())]
    stock = np.linspace(-0.02, 0.02, 240)
    market = np.linspace(-0.01, 0.01, 240)
    monkeypatch.setattr(forecast_v21, "aligned", lambda symbol: (dates, stock, market))
    result = forecast_v21.explain("HDFCBANK.NS")
    assert result["production_probability"] == 0.7
    assert result["decision"] == "abstain_stale_data"
    assert result["historical_base_rate"]["observations"] == 12


def test_verified_event_scenario_keeps_production_probability(monkeypatch):
    monkeypatch.setattr(forecast_v21, "explain", lambda symbol: {
        "status": "available", "symbol": symbol, "production_probability": 0.43,
        "horizon_sessions": 5})
    monkeypatch.setattr(forecast_v21, "inspect_event", lambda event: {"decision": "original_passage_verified"})
    market = np.linspace(-0.02, 0.02, 150)
    stock = market * 1.2 + 0.001 * np.sin(np.arange(150))
    monkeypatch.setattr(forecast_v21, "aligned", lambda symbol: ([], stock, market))
    result = forecast_v21.reassess(forecast_v21.Reassessment(symbol="HDFCBANK.NS", text="Quarterly revenue increased."))
    assert result["status"] == "verified_passage_scenario_completed"
    assert result["production_probability_before"] == result["production_probability_after"] == 0.43
    assert result["forecast_changed"] is False
    assert 0 <= result["event_scenario"]["scenario_probability_outperform"] <= 1


def test_historical_returns_and_deterministic_scenario():
    stock = np.full(60, np.log(1.01))
    market = np.full(60, np.log(1.005))
    context = forecast_v21.historical_context(stock, market)
    assert context[0]["company_return_pct"] == pytest.approx((1.01**5 - 1) * 100, abs=0.001)
    result = scenario(stock, market, -2, 5)
    assert result == scenario(stock, market, -2, 5)
    assert 0 <= result["scenario_probability_loss"] <= 1


def test_retrieval_failure_does_not_produce_evidence(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("evidence database unavailable")
    monkeypatch.setattr(evidence_v162, "retrieve", fail)
    with pytest.raises(OSError):
        evidence_v162.collect_verified("HDFCBANK.NS")


def test_full_application_rejects_invalid_payload():
    client = TestClient(app)
    response = client.post("/api/forecast-v21/reassess", json={"symbol": "HDFCBANK.NS", "text": "bad", "market_shock_pct": 50})
    assert response.status_code == 422


def test_verified_financial_event_requires_matching_official_passage(monkeypatch):
    text = "Revenue increased during the financial quarter."
    url = "https://www.rbi.org.in/filing.pdf"
    row = {"id": "p1", "text": text, "sha256": "a" * 64,
           "source_url": url, "locator": "Page 1"}
    monkeypatch.setattr(security_v20, "audit", lambda result: result)
    monkeypatch.setattr(security_v20, "inspect", lambda text: {"status": "pending_verification"})
    monkeypatch.setattr(security_v20, "collect_verified", lambda *args, **kwargs: [row])
    monkeypatch.setattr(security_v20, "document_check", lambda sha: {"usable": True})
    event = security_v20.Event(symbol="HDFCBANK.NS", text=text, source_url=url)
    result = security_v20.inspect_event(event)
    assert result["decision"] == "original_passage_verified"
    assert result["verified_evidence"]["evidence_id"] == "p1"
    assert result["forecast_changed"] is False
    event.source_url = "https://www.rbi.org.in.evil.example/filing.pdf"
    assert security_v20.inspect_event(event)["decision"] == "unverified_event"


def test_evidence_integration_deduplicates_and_preserves_existing(monkeypatch):
    monkeypatch.setattr(evidence_v162, "collect_verified", lambda symbol: [
        {"id": "existing"}, {"id": "new"}])
    payload = {"evidence": [{"id": "existing", "text": "old"}]}
    result = evidence_v162.integrate(payload, "HDFCBANK.NS")
    assert [row["id"] for row in result["evidence"]] == ["new", "existing"]
    assert result["official_evidence_count"] == 2
    with pytest.raises(RuntimeError):
        evidence_v162.integrate({"evidence": None}, "HDFCBANK.NS")


@pytest.mark.parametrize("value", [float("nan"), -0.1, 1.1, "bad"])
def test_invalid_forecast_artifact_fails_cleanly(monkeypatch, value):
    monkeypatch.setattr(forecast_v21, "load_report", lambda: {
        "forecasts": [{"symbol": "HDFCBANK.NS", "probability_outperform": value}]})
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        forecast_v21.explain("HDFCBANK.NS")
    assert error.value.status_code == 503
