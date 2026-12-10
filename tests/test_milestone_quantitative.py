from datetime import date, timedelta

import numpy as np
import pytest

from backend import (
    adaptive_v142,
    championship,
    expanded_validation,
    forecast_pro,
    macro_v143,
    quant_v3,
)


def prices():
    days = [(date(2020, 1, 1) + timedelta(days=i)).isoformat() for i in range(260)]
    market = [[d, 100 + i * .1, 1000] for i, d in enumerate(days)]
    stock = [[d, 100 + i * .2, 2000] for i, d in enumerate(days)]
    return days, market, stock


def test_forecast_dataset_labels_use_next_twenty_aligned_sessions():
    days, market, stock = prices()
    rows, latest = forecast_pro.dataset({'A': 'sector'}, {'^NSEI': market, 'A': stock})
    row = next(r for r in rows if r['date'] == days[200])
    assert row['outcome'] == days[220] and row['y'] == 1
    assert latest['A']['date'] == days[-1]


def test_forecast_features_do_not_look_into_future():
    _, market, stock = prices()
    p = np.log(np.array([r[1] for r in stock]))
    b = np.log(np.array([r[1] for r in market]))
    v = np.array([r[2] for r in stock])
    original = forecast_pro.features(p, b, v, 220)
    p[221:] += 10
    b[221:] -= 5
    v[221:] *= 10
    np.testing.assert_array_equal(original, forecast_pro.features(p, b, v, 220))


def test_expanded_dataset_aligns_labels_to_common_dates(monkeypatch):
    days, market, stock = prices()
    monkeypatch.setattr(expanded_validation, 'read_prices', lambda: {
        '^NSEI': {r[0]: r[1] for r in market}, 'A': {r[0]: r[1] for r in stock}})
    rows, latest = expanded_validation.dataset()
    assert rows[0][0] == days[120] and rows[0][1] == days[140]
    assert rows[0][4] == 1 and latest['A']['date'] == days[-1]


def test_macro_features_exclude_recent_observations():
    days, market, _ = prices()
    prepared = {'commodity': (days, np.array([r[1] for r in market]))}
    original = macro_v143.macro_features(prepared, days[200])
    prepared['commodity'][1][199:] = 100000
    np.testing.assert_array_equal(original, macro_v143.macro_features(prepared, days[200]))


def test_macro_features_abstain_on_stale_data():
    days, market, _ = prices()
    prepared = {'commodity': (days[:100], np.array([r[1] for r in market[:100]]))}
    assert macro_v143.macro_features(prepared, days[130]) is None


@pytest.mark.parametrize('probabilities,labels,expected', [
    ([.2, .8], [0, 1], .2), ([.1, .1], [0, 0], .1), ([.5, .5], [0, 1], 0),
])
def test_calibration_error_matches_bin_error(probabilities, labels, expected):
    assert adaptive_v142.ece(np.array(labels), np.array(probabilities)) == pytest.approx(expected)


def test_recency_weights_are_normalized_and_ordered():
    weights = adaptive_v142.recency_weights([{'date': '2020-01-01'}, {'date': '2021-01-01'}], 180)
    assert weights.mean() == pytest.approx(1) and weights[1] > weights[0]


def test_quant_features_remain_finite_for_constant_prices():
    features = quant_v3.features(np.full(250, 100.), np.full(250, 100.), np.zeros(250), 220)
    assert np.isfinite(features).all()


def test_championship_brier_score_is_mean_squared_probability_error():
    result = championship.metrics(np.array([0, 1]), np.array([.2, .8]))
    assert result['brier'] == pytest.approx(.04)
    assert result['accuracy'] == 1
