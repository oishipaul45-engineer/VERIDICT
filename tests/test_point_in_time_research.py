import csv
from datetime import date, timedelta

import numpy as np
import pytest

from backend import adaptive_v142, macro_v143, quant_v3


def test_quant_labels_use_future_twenty_session_relative_return():
    days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(230)]
    benchmark = [[day, 100 + i * .1, 100] for i, day in enumerate(days)]
    company = [[day, 100 + i * .2, 200] for i, day in enumerate(days)]
    rows, latest = quant_v3.build_dataset({'^NSEI': benchmark, 'A': company})
    assert rows[0][0] == days[200] and rows[0][1] == days[220]
    assert rows[0][3] == 1 and latest['A']['date'] == days[-1]
    assert all(row[1] > row[0] for row in rows)


def test_quant_features_ignore_future_values():
    company = np.linspace(100, 180, 250)
    benchmark = np.linspace(100, 150, 250)
    volumes = np.full(250, 1000.)
    before = quant_v3.features(company, benchmark, volumes, 220)
    company[221:] *= 10
    benchmark[221:] *= 3
    volumes[221:] *= 50
    np.testing.assert_array_equal(before, quant_v3.features(company, benchmark, volumes, 220))


def test_fundamental_features_exclude_same_day_and_stale_records():
    values = [1., 2., 3., 4.]
    records = {'A': [('2025-01-01', values, 'https://example.org/a')]}
    assert macro_v143.fundamental_features(records, 'A', '2025-01-01') is None
    np.testing.assert_allclose(macro_v143.fundamental_features(records, 'A', '2025-01-02'), values + [1.])
    assert macro_v143.fundamental_features(records, 'A', '2025-08-01') is None
    assert macro_v143.fundamental_features(records, 'B', '2025-01-02') is None


@pytest.mark.parametrize(('published', 'period', 'source', 'revenue', 'expected'), [
    ('2025-02-01', '2024-12-31', 'https://example.org/a', '1.2', True),
    ('2025-02-01', '2025-03-31', 'https://example.org/a', '1.2', False),
    ('2025-02-01', '2024-12-31', 'http://example.org/a', '1.2', False),
    ('invalid', '2024-12-31', 'https://example.org/a', '1.2', False),
    ('2025-02-01', '2024-12-31', 'https://example.org/a', 'NaN', False),
])
def test_fundamental_import_requires_valid_point_in_time_rows(tmp_path, monkeypatch, published, period, source, revenue, expected):
    monkeypatch.setattr(macro_v143, 'DATA', tmp_path)
    fields = ['symbol', 'published_at', 'period_end', 'source_url', 'revenue_growth_yoy',
              'eps_growth_yoy', 'operating_margin', 'debt_to_equity']
    with (tmp_path / 'fundamentals_point_in_time.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerow({'symbol': 'A', 'published_at': published, 'period_end': period, 'source_url': source,
                         'revenue_growth_yoy': revenue, 'eps_growth_yoy': '1', 'operating_margin': '1', 'debt_to_equity': '1'})
    assert ('A' in macro_v143.fundamentals()) is expected


def test_macro_prepare_orders_and_deduplicates_observations():
    result = macro_v143.prepare_macro({'x': {'rows': [['2025-01-02', 2], ['2025-01-01', 1], ['2025-01-02', 3]]}})
    assert result['x'][0] == ['2025-01-01', '2025-01-02']
    np.testing.assert_array_equal(result['x'][1], [1, 3])


def test_sector_prior_uses_only_training_labels():
    train = [{'sector': 'A', 'y': 1}, {'sector': 'A', 'y': 1}, {'sector': 'B', 'y': 0}]
    target = [{'sector': 'A', 'y': 0}, {'sector': 'C', 'y': 1}]
    prior = adaptive_v142.sector_prior(train, target)
    assert prior[0] == pytest.approx((2 + 100 * (2 / 3)) / 102)
    assert prior[1] == pytest.approx(2 / 3)
