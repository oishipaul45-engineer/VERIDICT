import numpy as np
import pytest

from backend import risk_v18


@pytest.mark.parametrize('returns', [[], [np.nan], [np.inf], [-1.01], [[.1, .2]]])
def test_invalid_risk_return_series_rejected(returns):
    with pytest.raises(ValueError):
        risk_v18.metrics(returns)


def test_risk_measures_on_known_returns():
    result = risk_v18.metrics([.1, -.2, .05])
    assert result['total_return_pct'] == pytest.approx(-7.6)
    assert result['max_drawdown_pct'] == pytest.approx(20)
    assert result['daily_expected_shortfall_pct'] >= result['daily_var_95_pct']


def test_constant_returns_have_finite_risk_metrics():
    result = risk_v18.metrics(np.zeros(20))
    assert result['sharpe_zero_rate'] == 0
    assert result['daily_var_95_pct'] == 0
    assert result['max_drawdown_pct'] == 0


def test_single_asset_optimisation_preserves_cash_and_position_caps():
    settings = risk_v18.Settings(max_position=.5, max_sector=.5, minimum_cash=.1)
    weights = risk_v18.optimise(np.zeros((60, 1)), ['Technology'], settings)
    assert weights.shape == (1,)
    assert weights[0] == pytest.approx(.5)
    assert weights.sum() <= 1 - settings.minimum_cash


@pytest.mark.parametrize(('train', 'sectors'), [
    (np.zeros((0, 2)), ['A', 'B']),
    (np.zeros((20, 0)), []),
    (np.zeros((20, 2)), ['A']),
    (np.full((20, 1), np.nan), ['A']),
    (np.full((20, 1), -1.01), ['A']),
])
def test_invalid_optimisation_history_is_rejected(train, sectors):
    with pytest.raises(ValueError):
        risk_v18.optimise(train, sectors, risk_v18.Settings())
