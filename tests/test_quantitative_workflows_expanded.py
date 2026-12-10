import json
import sqlite3
from datetime import date, timedelta

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

from backend import (
    adaptive_v142,
    championship,
    expanded_validation,
    forecast_pro,
    macro_v143,
    quant_v3,
)


def sample_rows(count, *, start=0):
    base = date(2020, 1, 1)
    return [
        {'date': (base + timedelta(days=start + i)).isoformat(),
         'x': np.array([(-1.) ** i, (i % 7) / 7]),
         'technical': np.array([(-1.) ** i, (i % 7) / 7]),
         'y': i % 2}
        for i in range(count)
    ]


@pytest.mark.parametrize('name', ['Unweighted logistic', 'Adaptive logistic 180D', 'Adaptive logistic 365D'])
def test_adaptive_models_train_and_calibrate_on_separate_windows(name):
    train, calibration = sample_rows(80), sample_rows(30, start=100)
    model, scaler, calibrator = adaptive_v142.fit_model(name, train, calibration)
    values = adaptive_v142.calibrated(model, scaler, calibrator, np.stack([r['x'] for r in calibration]))
    assert values.shape == (30,)
    assert np.isfinite(values).all() and np.all((values >= 0) & (values <= 1))
    assert values[1] > values[0]


def test_adaptive_unknown_model_is_rejected():
    with pytest.raises(ValueError, match='Unknown|unexpected|invalid|bogus'):
        adaptive_v142.fit_model('bogus', sample_rows(10), sample_rows(10, start=20))


@pytest.mark.parametrize('architecture', ['logistic', 'boosting'])
def test_macro_model_fit_calibrates_and_predicts_finite_probabilities(architecture):
    train, calibration = sample_rows(100), sample_rows(30, start=120)
    bundle = macro_v143.fit(train, calibration, 'technical', architecture)
    values = macro_v143.predict(bundle, calibration, 'technical')
    assert values.shape == (30,)
    assert np.isfinite(values).all() and np.all((values >= 0) & (values <= 1))
    if architecture == 'logistic':
        assert values[1] > values[0]


def test_macro_prepare_joins_asof_features_without_training_on_unverified_fundamentals(monkeypatch):
    rows = [{'date': '2020-04-01', 'symbol': name, 'x': np.arange(18, dtype=float), 'y': i}
            for i, name in enumerate(['A', 'B'])]
    calls = []
    monkeypatch.setattr(macro_v143, 'load_cached', lambda: ({}, {}))
    monkeypatch.setattr(macro_v143, 'dataset', lambda *_: (rows, {}))
    monkeypatch.setattr(macro_v143, 'macro_data', lambda: {'macro': {'rows': []}})
    monkeypatch.setattr(macro_v143, 'prepare_macro', lambda _: {})
    monkeypatch.setattr(macro_v143, 'macro_features', lambda _, day: calls.append(day) or np.array([1., 2., 3.]))
    monkeypatch.setattr(macro_v143, 'fundamentals', lambda: {'A': [('2020-03-01', [9., 9., 9., 9.], 'https://example.org')]})
    output, _, _ = macro_v143.prepare()
    assert len(output) == 2 and calls == ['2020-04-01']
    np.testing.assert_array_equal(output[0]['macro'][-3:], [2., 16., 42.])
    assert len(output[0]['macro']) == 24
    np.testing.assert_array_equal(output[0]['macro'], output[1]['macro'])


def test_macro_prepare_fails_when_no_observations_align(monkeypatch):
    monkeypatch.setattr(macro_v143, 'load_cached', lambda: ({}, {}))
    monkeypatch.setattr(macro_v143, 'dataset', lambda *_: ([{'date': '2020-01-01'}], {}))
    monkeypatch.setattr(macro_v143, 'macro_data', dict)
    monkeypatch.setattr(macro_v143, 'prepare_macro', lambda _: {})
    monkeypatch.setattr(macro_v143, 'macro_features', lambda *_: None)
    monkeypatch.setattr(macro_v143, 'fundamentals', dict)
    with pytest.raises(RuntimeError, match='No aligned observations'):
        macro_v143.prepare()


def test_quant_fold_purges_outcomes_across_train_calibration_validation_and_test(monkeypatch):
    dates = [f'{i:04d}' for i in range(1500)]
    rows = [(dates[i], dates[i + 20], np.array([float(i), float(i % 2)]), i % 2)
            for i in range(len(dates) - 20)]
    seen = []
    class Recorder:
        def __init__(self):
            self.model = LogisticRegression(max_iter=1000)
        def fit(self, x, y):
            seen.append(('train', x[:, 0].copy()))
            self.model.fit(x, y)
            return self
        def predict_proba(self, x):
            seen.append(('prediction', x[:, 0].copy()))
            return self.model.predict_proba(x)
    monkeypatch.setattr(quant_v3, 'candidates', lambda: {'fixture': Recorder()})
    result, bundle = quant_v3.evaluate_fold(rows, dates, (.4, .6, .8, 1.))
    train = next(x for kind, x in seen if kind == 'train')
    predictions = [x for kind, x in seen if kind == 'prediction']
    assert train.max() + 20 < predictions[0].min()
    assert predictions[0].max() + 20 < predictions[1].min()
    assert predictions[1].max() + 20 < predictions[-1].min()
    assert result['train_rows'] == len(train)
    assert 0 <= result['test']['brier'] <= 1
    assert bundle['winner'] in ('fixture', 'Ensemble')


def test_quant_fold_rejects_insufficient_or_constant_labels():
    dates = [f'{i:04d}' for i in range(100)]
    rows = [(dates[i], dates[i + 1], np.array([float(i)]), 0) for i in range(99)]
    with pytest.raises(RuntimeError, match='Insufficient fold data'):
        quant_v3.evaluate_fold(rows, dates, (.4, .6, .8, 1.))


def test_forecast_cache_reuses_sufficient_rows_without_network(tmp_path, monkeypatch):
    monkeypatch.setattr(forecast_pro, 'CACHE', tmp_path)
    rows = [['2025-01-01', 100, 1]] * 251
    (tmp_path / 'A.json').write_text(json.dumps(rows))
    monkeypatch.setattr(forecast_pro.httpx, 'Client', lambda **_: pytest.fail('network must not be called'))
    assert forecast_pro.fetch('A') == ('A', rows)


def test_forecast_provider_failure_uses_local_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(forecast_pro, 'CACHE', tmp_path)
    monkeypatch.setattr(forecast_pro, 'DB', tmp_path / 'market.sqlite')
    with sqlite3.connect(forecast_pro.DB) as conn:
        conn.execute('CREATE TABLE prices(symbol TEXT, ts INTEGER, adjusted REAL, volume REAL)')
        conn.execute('INSERT INTO prices VALUES (?, ?, ?, ?)', ('A', 1704067200, 100, 5))
    def unavailable(**_):
        raise OSError('provider down')
    monkeypatch.setattr(forecast_pro.httpx, 'Client', unavailable)
    assert forecast_pro.fetch('A') == ('A', [['2024-01-01', 100., 5.]])


class ChartResponse:
    url = 'https://query1.finance.yahoo.com/v8/finance/chart/fixture'

    def raise_for_status(self):
        return None

    def json(self):
        stamps = [1704067200 + i * 86400 for i in range(252)]
        return {'chart': {'result': [{'timestamp': stamps, 'indicators': {'quote': [
            {'close': [100. + i for i in range(252)], 'volume': [10] * 252}
        ]}}]}}


def test_macro_provider_retry_and_cache_are_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(macro_v143, 'CACHE', tmp_path)
    calls = []
    class Client:
        def __init__(self, **_):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return False
        def get(self, *_args, **_kwargs):
            calls.append('get')
            if len(calls) == 1:
                raise OSError('temporary failure')
            return ChartResponse()
    monkeypatch.setattr(macro_v143.httpx, 'Client', Client)
    name, result = macro_v143.download_macro(('oil', 'CL=F'))
    assert name == 'oil' and len(result['rows']) == 252 and len(calls) == 2
    assert result['rows'][0] == ['2024-01-01', 100.]
    cached_name, cached = macro_v143.download_macro(('oil', 'CL=F'))
    assert (cached_name, cached) == (name, result) and len(calls) == 2


def test_macro_provider_failure_does_not_fabricate_data(tmp_path, monkeypatch):
    monkeypatch.setattr(macro_v143, 'CACHE', tmp_path)
    calls = []
    def failure(**_):
        calls.append(1)
        raise OSError('provider unavailable')
    monkeypatch.setattr(macro_v143.httpx, 'Client', failure)
    assert macro_v143.download_macro(('oil', 'CL=F')) == ('oil', None)
    assert len(calls) == 2 and not (tmp_path / 'oil.json').exists()


def test_quant_provider_retry_exhaustion_has_no_fake_records(tmp_path, monkeypatch):
    monkeypatch.setattr(quant_v3, 'CACHE', tmp_path)
    monkeypatch.setattr(quant_v3.time, 'sleep', lambda _: None)
    calls = []
    def failure(*_, **__):
        calls.append(1)
        raise OSError('provider unavailable')
    monkeypatch.setattr(quant_v3.httpx, 'get', failure)
    assert quant_v3.download('A') == ('A', [])
    assert len(calls) == 3 and not (tmp_path / 'A.json').exists()


def test_quant_provider_data_is_cached_and_reused(tmp_path, monkeypatch):
    monkeypatch.setattr(quant_v3, 'CACHE', tmp_path)
    monkeypatch.setattr(quant_v3.httpx, 'get', lambda *_, **__: ChartResponse())
    symbol, rows = quant_v3.download('A')
    assert symbol == 'A' and len(rows) == 252
    assert rows[0] == ['2024-01-01', 100., 10.]
    monkeypatch.setattr(quant_v3.httpx, 'get', lambda *_, **__: pytest.fail('unexpected network'))
    assert quant_v3.download('A') == ('A', rows)


def test_forecast_pro_chronological_evaluation_purges_outcomes(monkeypatch):
    dates = [f'{i:04d}' for i in range(2100)]
    rows = [{'date': dates[i], 'outcome': dates[i + 20],
             'x': np.array([float(i), float(i % 2)]), 'y': i % 2}
            for i in range(len(dates) - 20)]
    seen = []
    class Recorder:
        def __init__(self):
            self.model = LogisticRegression(max_iter=1000)
        def fit(self, x, y):
            seen.append(('train', x[:, 0].copy()))
            self.model.fit(x, y)
            return self
        def predict_proba(self, x):
            seen.append(('prediction', x[:, 0].copy()))
            return self.model.predict_proba(x)
    monkeypatch.setattr(forecast_pro, 'models', lambda: {'fixture': Recorder()})
    reports, bundle = forecast_pro.evaluate(rows)
    assert len(reports) == 3 and bundle['winner'] in reports[-1]['validation_leaderboard']
    for index, (kind, train) in enumerate(seen):
        if kind != 'train':
            continue
        calibration = seen[index + 1][1]
        validation = seen[index + 2][1]
        assert train.max() + 20 < calibration.min()
        assert calibration.max() + 20 < validation.min()
    assert all(0 <= report['test']['brier'] <= 1 for report in reports)


def test_forecast_pro_rejects_unusable_chronological_evaluation():
    rows = [{'date': f'{i:04d}', 'outcome': f'{i+1:04d}', 'x': np.array([float(i)]), 'y': 0}
            for i in range(100)]
    with pytest.raises(RuntimeError, match='No valid chronological folds'):
        forecast_pro.evaluate(rows)


@pytest.mark.parametrize('available', [3, 4, 6])
def test_macro_aggregation_requires_at_least_four_valid_series(monkeypatch, available):
    monkeypatch.setattr(macro_v143, 'download_macro',
                        lambda item: (item[0], {'rows': []} if item[0] in list(macro_v143.MACRO)[:available] else None))
    if available < 4:
        with pytest.raises(RuntimeError, match='Fewer than four'):
            macro_v143.macro_data()
    else:
        assert len(macro_v143.macro_data()) == available


def test_adaptive_enrichment_ranks_only_observations_from_same_date():
    def row(day, magnitude):
        values = np.zeros(21, dtype=float)
        values[[2, 5, 8, 11, 14, 17, 20]] = magnitude
        return {'date': day, 'x': values}
    rows = [row('2020-01-01', 1), row('2020-01-01', 2), row('2020-01-02', -100)]
    result = adaptive_v142.enrich(rows)
    np.testing.assert_allclose(result[0]['x'][21:28], .25)
    np.testing.assert_allclose(result[1]['x'][21:28], .75)
    np.testing.assert_allclose(result[2]['x'][21:28], .5)


def test_championship_dataset_aligns_and_labels_temporary_market_database(tmp_path, monkeypatch):
    path = tmp_path / 'market.sqlite3'
    monkeypatch.setattr(championship, 'DB', path)
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE sources(symbol TEXT, sector TEXT, url TEXT, fetched_at TEXT)')
        conn.execute('CREATE TABLE prices(symbol TEXT, ts INTEGER, close REAL, adjusted REAL)')
        conn.executemany('INSERT INTO sources VALUES(?,?,?,?)', [
            ('A', 'Technology', 'https://example.org/a', '2025-01-01'),
            ('^NSEI', 'Benchmark', 'https://example.org/b', '2025-01-01')])
        conn.executemany('INSERT INTO prices VALUES(?,?,?,?)', [
            (symbol, 1577836800 + i * 86400, 100 + slope * i, 100 + slope * i)
            for symbol, slope in [('A', 2), ('^NSEI', 1)] for i in range(100)])
    rows, latest, sources = championship.dataset()
    assert len(rows) == 20 and rows[0][0] == '2020-03-01' and rows[0][1] == '2020-03-21'
    assert rows[0][3] == 1 and latest[0][0] == 'A'
    assert sources['A'][0] == 'Technology'


def test_expanded_validation_read_prices_filters_nonpositive_values(tmp_path, monkeypatch):
    path = tmp_path / 'market.sqlite3'
    monkeypatch.setattr(expanded_validation, 'DB', path)
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE prices(symbol TEXT, ts INTEGER, adjusted REAL)')
        conn.executemany('INSERT INTO prices VALUES(?,?,?)', [
            ('A', 1704067200, 100.), ('A', 1704153600, -1.), ('A', 1704240000, 110.)])
    assert expanded_validation.read_prices() == {'A': {'2024-01-01': 100., '2024-01-03': 110.}}


def chronological_rows():
    base = date(2016, 1, 1)
    result = []
    for i in range(1800):
        stamp = (base + timedelta(days=i)).isoformat()
        outcome = (base + timedelta(days=i + 20)).isoformat()
        x = np.array([float(i % 2), float(i % 7) / 7])
        result.append({'date': stamp, 'outcome': outcome, 'x': x, 'y': i % 2,
                       'sector': 'A', 'technical': x, 'macro': np.r_[x, float(i % 11) / 11]})
    return result


def test_adaptive_evaluation_uses_purged_train_and_calibration_windows(monkeypatch):
    records = []
    partitions = []
    original_fit = adaptive_v142.fit_model
    original_partitions = adaptive_v142.chronological_partitions
    def record_fit(name, train, calibration):
        records.append((max(row['outcome'] for row in train), min(row['date'] for row in calibration)))
        return original_fit(name, train, calibration)
    def record_partitions(*args):
        result = original_partitions(*args)
        partitions.append(result[1])
        return result
    monkeypatch.setattr(adaptive_v142, 'fit_model', record_fit)
    monkeypatch.setattr(adaptive_v142, 'chronological_partitions', record_partitions)
    reports, bundle = adaptive_v142.evaluate(chronological_rows())
    assert len(reports) == 3 and len(records) == 12
    assert all(train_end < calibration_start for train_end, calibration_start in records)
    for train, calibration, validation, test in partitions:
        assert max(row['outcome'] for row in train) < min(row['date'] for row in calibration)
        assert max(row['outcome'] for row in calibration) < min(row['date'] for row in validation)
        assert max(row['outcome'] for row in validation) < min(row['date'] for row in test)
    assert all(0 <= report['test']['brier'] <= 1 for report in reports)
    assert bundle['winner'] == reports[-1]['winner']


def test_macro_evaluation_compares_baselines_without_future_label_overlap(monkeypatch):
    records = []
    predictions = []
    original_fit = macro_v143.fit
    original_predict = macro_v143.predict
    def record_fit(train, calibration, feature, architecture):
        records.append((max(row['outcome'] for row in train), min(row['date'] for row in calibration),
                        max(row['outcome'] for row in calibration)))
        return original_fit(train, calibration, feature, architecture)
    def record_predict(bundle, rows, feature):
        predictions.append((min(row['date'] for row in rows), max(row['outcome'] for row in rows)))
        return original_predict(bundle, rows, feature)
    monkeypatch.setattr(macro_v143, 'fit', record_fit)
    monkeypatch.setattr(macro_v143, 'predict', record_predict)
    reports, bundle = macro_v143.evaluate(chronological_rows())
    assert len(reports) == 3 and len(records) == 12
    for index, (train_end, calibration_start, calibration_end) in enumerate(records):
        validation_start, validation_end = predictions[index * 2]
        test_start, _ = predictions[index * 2 + 1]
        assert train_end < calibration_start
        assert calibration_end < validation_start and validation_end < test_start
    assert all(0 <= report['selected_test']['brier'] <= 1 for report in reports)
    assert bundle['winner'] == reports[-1]['winner']
