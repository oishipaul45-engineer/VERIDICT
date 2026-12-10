"""Offline regression tests for research data and scenario contracts."""
import json
import sqlite3

import numpy as np
import pytest
from fastapi import HTTPException

from backend import research


@pytest.fixture
def history_db(tmp_path, monkeypatch):
    db = tmp_path / 'market.sqlite3'
    monkeypatch.setattr(research, 'DB', db)
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE prices(symbol TEXT, ts INTEGER, adjusted REAL)')
        conn.executemany('INSERT INTO prices VALUES (?, ?, ?)', [
            (symbol, 1700000000 + i * 86400, 100 + slope * i)
            for symbol, slope, start, stop in [('A', 2, 0, 65), ('B', 1, 3, 68), ('C', 1, 10, 70)]
            for i in range(start, stop)
        ])
        conn.execute("INSERT INTO prices VALUES ('A', 1, -10)")
    return db


def test_missing_database(tmp_path, monkeypatch):
    monkeypatch.setattr(research, 'DB', tmp_path / 'missing.sqlite3')
    with pytest.raises(HTTPException) as error:
        research.history('A')
    assert error.value.status_code == 503


def test_uninitialised_database(tmp_path, monkeypatch):
    db = tmp_path / 'empty.sqlite3'
    sqlite3.connect(db).close()
    monkeypatch.setattr(research, 'DB', db)
    with pytest.raises(HTTPException) as error:
        research.history('A')
    assert error.value.status_code == 503


def test_history_filters_nonpositive_prices(history_db):
    history = research.history('A')
    assert len(history) == 65
    assert min(history.values()) == 100
    assert list(history) == sorted(history)


def test_missing_symbol(history_db):
    with pytest.raises(HTTPException) as error:
        research.history('UNKNOWN')
    assert error.value.status_code == 404


def test_alignment_uses_only_common_sessions(history_db):
    dates, prices, returns = research.aligned(['A', 'B'])
    assert len(dates) == 62
    assert prices.shape == (62, 2)
    assert returns.shape == (61, 2)
    np.testing.assert_allclose(prices[0], [106, 103])
    np.testing.assert_allclose(returns[0], [2 / 106, 1 / 103])


def test_insufficient_overlap(history_db):
    with pytest.raises(HTTPException) as error:
        research.aligned(['A', 'C'])
    assert error.value.status_code == 422


def test_forecast_lookup(tmp_path, monkeypatch):
    monkeypatch.setattr(research, 'ROOT', tmp_path)
    (tmp_path / 'data').mkdir()
    report = {'model': 'fixture', 'forecasts': [{'symbol': 'A', 'probability_outperform': .6}]}
    (tmp_path / 'data' / 'forecasts.json').write_text(json.dumps(report), encoding='utf-8')
    row, actual = research.forecast('A')
    assert row == report['forecasts'][0]
    assert actual == report
    with pytest.raises(HTTPException) as error:
        research.forecast('B')
    assert error.value.status_code == 404


@pytest.mark.parametrize('symbol', ['UNKNOWN', '^NSEI'])
def test_company_rejects_invalid_symbol(monkeypatch, symbol):
    monkeypatch.setattr(research, 'snapshot', lambda: [{'symbol': '^NSEI'}])
    with pytest.raises(HTTPException) as error:
        research.company(symbol)
    assert error.value.status_code == 404


def test_replay_normalisation_and_drawdown(monkeypatch):
    prices = np.array([[100, 200], [120, 220], [90, 210]], dtype=float)
    monkeypatch.setattr(research, 'aligned', lambda _: ([1700000000, 1700086400, 1700172800], prices, None))
    result = research.replay('A')
    assert result['sessions'] == 3
    assert result['observations'][0]['company'] == 100
    assert result['observations'][1]['company'] == 120
    assert result['observations'][2]['drawdown_pct'] == pytest.approx(-25)
    assert result['observations'][2]['benchmark'] == pytest.approx(105)


def test_shock_price_floor(monkeypatch):
    monkeypatch.setattr(research, 'company', lambda _: {'beta': 3, 'company': {'price': 100}})
    result = research.shock(research.Shock(symbol='A', market_shock_pct=-40))
    assert result['scenario_price'] == 0
    assert result['scenario_only'] is True
