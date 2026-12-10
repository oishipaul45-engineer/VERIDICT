"""Behavioral checks for chronological research folds with deterministic providers."""
from datetime import date, timedelta

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from backend import (
    adaptive_v142,
    championship,
    expanded_validation,
    forecast_pro,
    macro_v143,
)
from backend.research_validation import (
    choose_confidence_threshold,
    chronological_partitions,
)


def research_rows():
    start = date(2020, 1, 1)
    return [
        {"date": (start + timedelta(days=i)).isoformat(),
         "outcome": (start + timedelta(days=i + 10)).isoformat(),
         "sector": "Financials" if i % 3 else "Technology",
         "x": np.array([float(i), float(i % 2)]), "y": i % 2}
        for i in range(1600)
    ]


def expected_counts(rows, split):
    dates = sorted({row["date"] for row in rows})
    a, b, c, d = [dates[min(len(dates)-1, int(len(dates)*f))] for f in split]
    return (sum(row["outcome"] < a for row in rows),
            sum(row["date"] >= a and row["outcome"] < b for row in rows),
            sum(row["date"] >= b and row["outcome"] < c for row in rows),
            sum(row["date"] >= c and row["outcome"] <= d for row in rows))


class FixedModel:
    def __init__(self, **_kwargs):
        pass

    def fit(self, _x, _y):
        return self

    def predict_proba(self, x):
        return np.tile([0.5, 0.5], (len(x), 1))


@pytest.mark.parametrize("module", [forecast_pro, adaptive_v142])
def test_evaluate_preserves_fold_counts_and_baseline_scores(monkeypatch, module):
    rows = research_rows()
    if module is forecast_pro:
        monkeypatch.setattr(module, "models", lambda: {"Fixture model": FixedModel()})
        monkeypatch.setattr(module, "LogisticRegression", FixedModel)
    else:
        monkeypatch.setattr(module, "fit_model", lambda *_args: (None, None, None))
        monkeypatch.setattr(module, "calibrated", lambda _model, _scaler, _calibrator, x: np.full(len(x), 0.5))
    reports, bundle = module.evaluate(rows)
    assert len(reports) == 3
    splits = [(0.40, 0.50, 0.60, 0.75), (0.55, 0.65, 0.75, 0.85), (0.65, 0.75, 0.85, 1.00)]
    for report, split in zip(reports, splits, strict=True):
        assert tuple(report[key] for key in ("train_rows", "calibration_rows", "validation_rows", "test_rows")) == expected_counts(rows, split)
        assert report["test"]["brier"] == pytest.approx(0.25, abs=0.01)
        assert 0.0 <= report["selective_coverage"] <= 1.0
    assert bundle["winner"] == reports[-1]["winner"]


def test_partitions_purge_crossing_outcomes_and_preserve_test_endpoint():
    rows = research_rows()
    (a, b, c, d), (train, calibration, validation, test) = chronological_partitions(
        rows, (0.4, 0.5, 0.6, 0.75)
    )
    assert max(r['outcome'] for r in train) < a <= min(r['date'] for r in calibration)
    assert max(r['outcome'] for r in calibration) < b <= min(r['date'] for r in validation)
    assert max(r['outcome'] for r in validation) < c <= min(r['date'] for r in test)
    assert max(r['outcome'] for r in test) <= d
    assert sum(map(len, (train, calibration, validation, test))) < len(rows)


def test_threshold_uses_validation_accuracy_and_minimum_coverage():
    probabilities = np.array([0.51, 0.55, 0.60, 0.8])
    labels = np.array([0, 0, 1, 1])
    assert choose_confidence_threshold(labels, probabilities) == 0.58


def test_equal_validation_accuracy_keeps_lowest_threshold():
    assert choose_confidence_threshold(np.array([0, 1]), np.array([0.1, 0.9])) == 0.5


@pytest.mark.parametrize("module", [forecast_pro, adaptive_v142])
def test_insufficient_history_does_not_produce_a_fold(module):
    with pytest.raises(RuntimeError, match="No valid"):
        module.evaluate(research_rows()[:50])


def test_chronological_evaluation_trains_and_calibrates_real_model(monkeypatch):
    monkeypatch.setattr(forecast_pro, "models", lambda: {
        "Logistic fixture": make_pipeline(StandardScaler(), LogisticRegression(max_iter=500))
    })
    reports, bundle = forecast_pro.evaluate(research_rows())
    assert len(reports) == 3
    assert all(report["winner"] in {"Logistic fixture", "Top-two ensemble"} for report in reports)
    assert all(report["test"]["brier"] < 0.02 for report in reports)
    assert bundle["models"]["Logistic fixture"][1].classes_.tolist() == [0, 1]


def test_macro_evaluation_uses_purged_folds_and_abstains_without_confidence(monkeypatch):
    rows = research_rows()
    monkeypatch.setattr(macro_v143, "fit", lambda *_args: object())
    monkeypatch.setattr(macro_v143, "predict", lambda _model, part, _feature: np.full(len(part), 0.5))
    reports, bundle = macro_v143.evaluate(rows)
    assert len(reports) == 3
    splits = [(0.40, 0.50, 0.60, 0.75), (0.55, 0.65, 0.75, 0.85), (0.65, 0.75, 0.85, 1.00)]
    for report, split in zip(reports, splits, strict=True):
        assert report["test_rows"] == expected_counts(rows, split)[3]
        assert report["selected_test"]["brier"] == pytest.approx(0.25, abs=0.01)
        assert report["confidence_threshold"] is None
        assert report["coverage"] == 0
    assert bundle["winner"] == reports[-1]["winner"]


@pytest.mark.parametrize("winner", ["constant", "recent", "neutral"])
def test_macro_baseline_winners_never_issue_a_confidence_signal(winner):
    assert macro_v143.macro_confidence_threshold(winner, np.array([0, 1]), np.array([0.1, 0.9])) is None


def test_macro_confidence_requires_coverage_and_validation_accuracy():
    labels = np.array([0, 0, 1, 1])
    probabilities = np.array([0.51, 0.55, 0.60, 0.8])
    assert macro_v143.macro_confidence_threshold("macro_logistic", labels, probabilities) == 0.57
    assert macro_v143.macro_confidence_threshold("macro_logistic", np.zeros(10), np.array([0.8] + [0.5] * 9)) is None


def test_championship_run_preserves_purged_counts_and_outputs(monkeypatch, tmp_path):
    rows = research_rows()
    tuples = [(r['date'], r['outcome'], r['x'].tolist(), r['y']) for r in rows]
    latest = [('A', '2025-01-01', [0., 0.])]
    sources = {'A': ('Sector', 'https://example.org/a', 'time'), '^NSEI': ('Index', 'https://example.org/b', 'time')}
    monkeypatch.setattr(championship, 'dataset', lambda: (tuples, latest, sources))
    monkeypatch.setattr(championship, 'models', lambda: {'Logistic Regression': FixedModel()})
    monkeypatch.setattr(championship, 'LogisticRegression', FixedModel)
    monkeypatch.setattr(championship, 'DB', tmp_path / 'market.sqlite')
    report = championship.run()
    days = sorted({r['date'] for r in rows})
    a, b, c = (days[int(len(days)*fraction)] for fraction in (0.4, 0.6, 0.8))
    assert report['train_rows'] == sum(r['outcome'] < a for r in rows)
    assert report['calibration_rows'] == sum(r['date'] >= a and r['outcome'] < b for r in rows)
    assert report['validation_rows'] == sum(r['date'] >= b and r['outcome'] < c for r in rows)
    assert report['test_rows'] == sum(r['date'] >= c for r in rows)
    assert report['brier'] == pytest.approx(.25)
    assert report['forecasts'][0]['probability_outperform'] == .5
    assert (tmp_path / 'championship.json').is_file()


def test_expanded_run_preserves_fold_counts_and_report(monkeypatch, tmp_path):
    rows = research_rows()
    tuples = [(r['date'], r['outcome'], 'A', r['x'], r['y']) for r in rows]
    monkeypatch.setattr(expanded_validation, 'dataset', lambda: (tuples, {'A': {'date': '2025-01-01'}}))
    monkeypatch.setattr(expanded_validation, 'candidates', lambda: {'Fixture': FixedModel()})
    monkeypatch.setattr(expanded_validation, 'LogisticRegression', FixedModel)
    monkeypatch.setattr(expanded_validation, 'ROOT', tmp_path)
    (tmp_path / 'data').mkdir()
    report = expanded_validation.run()
    splits = [(0.35, 0.45, 0.55, 0.70), (0.50, 0.60, 0.70, 0.85), (0.65, 0.75, 0.85, 1.00)]
    assert len(report['folds']) == 3
    for fold, split in zip(report['folds'], splits, strict=True):
        assert tuple(fold[key] for key in ('train_rows', 'calibration_rows', 'validation_rows', 'test_rows')) == expected_counts(rows, split)
        assert fold['test']['brier'] == pytest.approx(.25)
    assert not report['production_model_changed']
    assert (tmp_path / 'data' / 'expanded_validation.json').is_file()
