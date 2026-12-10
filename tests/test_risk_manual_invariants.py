import numpy as np
import pytest

from backend import risk_v18


def test_walk_forward_applies_turnover_cost_before_return_and_allows_drift(monkeypatch):
    # First rebalance invests 50%; a 100 bp cost on turnover is 0.5% of capital.
    matrix = np.zeros((254, 2))
    matrix[252] = [.1, 0]
    monkeypatch.setattr(risk_v18, 'optimise', lambda train, sectors, settings: np.array([.5, 0.]))
    dates = [1700000000 + i * 86400 for i in range(254)]
    settings = risk_v18.Settings(capital=10000, transaction_cost_bps=100, rebalance_sessions=5)
    result = risk_v18.walk_forward(dates, ['A', 'B'], ['X', 'Y'], matrix, np.zeros(254), settings)
    assert result['ending_value'] == pytest.approx(10000 * (1 - .005) * 1.05)
    assert result['benchmark_ending_value'] == 10000
    assert result['rebalances'][0]['turnover_pct'] == 50
    assert result['rebalances'][0]['transaction_cost_pct'] == .5
    assert result['rebalances'][0]['training_end'] != result['rebalances'][0]['date']


@pytest.mark.parametrize('asset_return', [0., .01, -.01])
def test_constant_return_monte_carlo_matches_independent_compounding(asset_return):
    matrix = np.full((20, 1), asset_return)
    result = risk_v18.monte_carlo(matrix, np.array([.5]), 10000)
    expected = round(10000 * (1 + .5 * asset_return) ** 60, 2)
    assert result['lower_value'] == pytest.approx(expected)
    assert result['median_value'] == pytest.approx(expected)
    assert result['upper_value'] == pytest.approx(expected)
    assert result['loss_probability'] == (1 if asset_return < 0 else 0)


def test_historical_stress_windows_are_nonoverlapping_and_ranked():
    market = np.array([-.01] * 20 + [0.] * 20 + [-.02] * 20 + [0.] * 20)
    matrix = market.reshape(-1, 1)
    dates = [1700000000 + i * 86400 for i in range(len(market))]
    result = risk_v18.stress_windows(dates, matrix, market, np.array([1.]))
    assert result
    assert result[0]['market_return_pct'] == pytest.approx((.98 ** 20 - 1) * 100, abs=.001)
    assert result[0]['portfolio_return_pct'] == result[0]['market_return_pct']
    assert result == sorted(result, key=lambda row: row['market_return_pct'])
