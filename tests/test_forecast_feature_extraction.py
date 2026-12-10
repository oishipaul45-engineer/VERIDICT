from datetime import date, timedelta

import numpy as np
import pytest

from backend.forecast import prepare_training_rows


def test_rows_use_common_sessions_and_forward_label():
    days = [(date(2020, 1, 1) + timedelta(days=i)).isoformat() for i in range(100)]
    benchmark = {day: 100 + i for i, day in enumerate(days)}
    stock = {day: 100 + 2 * i for i, day in enumerate(days)}
    rows, latest = prepare_training_rows({'^NSEI': benchmark, 'A': stock})
    assert len(rows) == 20
    assert rows[0][0:2] == (days[60], days[80])
    assert rows[0][3] == 1 and latest[0][1] == days[-1]
    relative = np.log(stock[days[60]] / benchmark[days[60]]) - np.log(stock[days[40]] / benchmark[days[40]])
    assert rows[0][2][1] == pytest.approx(relative)


def test_features_do_not_look_ahead():
    days = [(date(2020, 1, 1) + timedelta(days=i)).isoformat() for i in range(100)]
    benchmark = dict.fromkeys(days, 100.)
    stock = dict.fromkeys(days, 100.)
    rows, _ = prepare_training_rows({'^NSEI': benchmark, 'A': stock})
    for day in days[61:]:
        stock[day] = 200.
    changed, _ = prepare_training_rows({'^NSEI': benchmark, 'A': stock})
    np.testing.assert_array_equal(rows[0][2], changed[0][2])
    assert rows[0][3] == 0 and changed[0][3] == 1


def test_missing_benchmark_is_not_silently_substituted():
    with pytest.raises(KeyError):
        prepare_training_rows({'A': {'2025-01-01': 100}})
