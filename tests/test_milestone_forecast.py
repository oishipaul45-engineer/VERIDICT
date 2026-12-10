import math

import pytest
from fastapi import HTTPException

from backend import forecast_v21


@pytest.mark.parametrize('model,baseline', [
    (math.nan, .25), (.2, math.inf), (-.1, .25), (1.1, .25),
    (.2, 0), (.2, 1.1), ('not-a-number', .25), (.2, None),
])
def test_invalid_validation_scores_do_not_create_model_skill(model, baseline):
    assert forecast_v21.brier_skill(model, baseline) is None


def test_unavailable_market_data_requires_abstention(monkeypatch):
    monkeypatch.setattr(forecast_v21, 'load_report', lambda: {'forecasts': [
        {'symbol': 'HDFCBANK.NS', 'probability_outperform': .72, 'horizon_sessions': 20}]})
    def unavailable(_):
        raise HTTPException(503, 'unavailable')
    monkeypatch.setattr(forecast_v21, 'aligned', unavailable)
    with pytest.raises(HTTPException) as error:
        forecast_v21.explain('HDFCBANK.NS')
    assert error.value.status_code == 503
    assert 'missing aligned market data' in error.value.detail


def test_brier_skill_uses_baseline_relative_error():
    assert forecast_v21.brier_skill(.2, .25) == pytest.approx(.2)
    assert forecast_v21.brier_skill(.3, .25) == pytest.approx(-.2)
