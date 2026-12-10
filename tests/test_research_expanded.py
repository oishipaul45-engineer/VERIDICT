
import datetime as dt
import sqlite3
from pathlib import Path

import joblib
import numpy as np
import pytest

import backend.adaptive_v142
import backend.championship
import backend.expanded_validation
import backend.forecast_pro

# Mocking modules to avoid network calls and use local DB
import backend.market
import backend.quant_v3


@pytest.fixture
def mock_db(tmp_path):
    db_path = tmp_path / "test_veridict.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE sources (symbol TEXT PRIMARY KEY, sector TEXT, url TEXT, fetched_at TEXT)")
    conn.execute("CREATE TABLE prices (symbol TEXT, ts INTEGER, close REAL, adjusted REAL, volume REAL)")

    # Insert synthetic data for 20 companies + benchmark
    symbols = ["^NSEI"] + [f"STOCK_{i}" for i in range(20)]
    sectors = ["Benchmark"] + ["IT", "FIN", "AUTO", "PHARMA", "METAL"] * 4

    start_date = dt.datetime(2020, 1, 1, tzinfo=dt.UTC)
    for i, symbol in enumerate(symbols):
        conn.execute("INSERT INTO sources VALUES (?, ?, ?, ?)", (symbol, sectors[i], f"http://{symbol}.com", "2026-12-10T00:00:00Z"))

        base_price = 100.0 + i * 10
        for d in range(1000): # 1000 days of data
            ts = int((start_date + dt.timedelta(days=d)).timestamp())
            price = base_price * (1 + 0.001 * d + 0.02 * np.random.randn())
            conn.execute("INSERT INTO prices VALUES (?, ?, ?, ?, ?)", (symbol, ts, price, price, 1000000.0))

    conn.commit()

    # Update backend.market.DB to point to this temp DB
    original_db = backend.market.DB
    backend.market.DB = db_path
    backend.expanded_validation.DB = db_path
    backend.championship.DB = db_path
    backend.quant_v3.DB = db_path
    backend.forecast_pro.DB = db_path

    yield db_path

    backend.market.DB = original_db
    conn.close()

def test_expanded_validation_flow(mock_db, tmp_path, monkeypatch):
    monkeypatch.setattr(backend.expanded_validation, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()

    # Test individual functions
    prices = backend.expanded_validation.read_prices()
    assert "^NSEI" in prices
    assert len(prices) > 10

    rows, latest = backend.expanded_validation.dataset()
    assert len(rows) > 0
    assert len(latest) > 0

    # Run the main flow
    report = backend.expanded_validation.run()
    assert "mean_brier" in report
    assert len(report["folds"]) > 0
    assert (tmp_path / "data" / "expanded_validation.json").exists()

def test_championship_flow(mock_db, tmp_path, monkeypatch):
    monkeypatch.setattr(backend.championship, "DB", mock_db)
    (tmp_path / "data").mkdir(exist_ok=True)

    # Use the real joblib.dump but redirect the path
    original_dump = joblib.dump
    def mock_dump(obj, filename):
        # Ensure we don't recurse if we are called with a path we just created
        target = tmp_path / Path(filename).name
        original_dump(obj, target)

    monkeypatch.setattr(joblib, "dump", mock_dump)

    # We need to monkeypatch the output directory
    class MockPath:
        def __init__(self, p):
            if isinstance(p, MockPath): self.p = p.p
            else: self.p = Path(p)
        def __truediv__(self, other): return MockPath(self.p / other)
        def write_text(self, text, encoding=None):
            (tmp_path / self.p.name).write_text(text, encoding=encoding)
        def __str__(self): return str(self.p)
        def __fspath__(self): return str(self.p)
        @property
        def parent(self): return MockPath(tmp_path)

    monkeypatch.setattr(backend.championship, "DB", MockPath(mock_db))

    report = backend.championship.run()
    assert "brier" in report
    assert "forecasts" in report
    assert (tmp_path / "championship.json").exists()

def test_research_edge_cases(mock_db, tmp_path, monkeypatch):
    # Test dataset with empty data
    def mock_read_prices_empty(): return {}
    monkeypatch.setattr(backend.expanded_validation, "read_prices", mock_read_prices_empty)

    with pytest.raises((KeyError, RuntimeError)):
        backend.expanded_validation.dataset()

    # Test with NaN values in features
    # backend.quant_v3.features uses nan_to_num, let's verify it
    processed = backend.quant_v3.features(np.array([1,2,3,4,5,6,7,8,9,10]*20), np.array([1,2,3,4,5,6,7,8,9,10]*20), np.array([100]*200), 199)
    assert np.isfinite(processed).all()

def test_failure_injection(mock_db, monkeypatch):
    # Mock httpx.get to fail
    def mock_get_fail(*args, **kwargs):
        raise RuntimeError("Network failure")
    monkeypatch.setattr(backend.quant_v3.httpx, "get", mock_get_fail)

    symbol, records = backend.quant_v3.download("FAIL_SYMBOL")
    assert symbol == "FAIL_SYMBOL"
    assert records == []

def test_quant_v3_dataset(mock_db, tmp_path, monkeypatch):
    # Mock download to return data from DB instead of network
    def mock_download(symbol):
        conn = sqlite3.connect(mock_db)
        rows = conn.execute("SELECT ts, adjusted, volume FROM prices WHERE symbol=?", (symbol,)).fetchall()
        records = [[dt.datetime.fromtimestamp(t, dt.UTC).date().isoformat(), p, v] for t, p, v in rows]
        conn.close()
        return symbol, records

    monkeypatch.setattr(backend.quant_v3, "download", mock_download)
    monkeypatch.setattr(backend.quant_v3, "ROOT", tmp_path)
    monkeypatch.setattr(backend.quant_v3, "CACHE", tmp_path / "quant_v3_cache")
    (tmp_path / "quant_v3_cache").mkdir()

    # Test dataset building
    symbols = ["^NSEI", "STOCK_0", "STOCK_1"]
    data = {s: mock_download(s)[1] for s in symbols}
    rows, latest = backend.quant_v3.build_dataset(data)
    assert len(rows) > 0
    assert "STOCK_0" in latest

def test_forecast_pro_fetch_fallback(mock_db, tmp_path, monkeypatch):
    monkeypatch.setattr(backend.forecast_pro, "DB", mock_db)
    monkeypatch.setattr(backend.forecast_pro, "CACHE", tmp_path / "cache")
    (tmp_path / "cache").mkdir()

    # Test fetch fallback to DB
    symbol, rows = backend.forecast_pro.fetch("STOCK_0")
    assert symbol == "STOCK_0"
    assert len(rows) > 0

def test_adaptive_v142_enrich(mock_db, tmp_path, monkeypatch):
    # Create some dummy rows for enrich
    rows = []
    rows.extend(
        {'date': '2023-01-01', 'sector': 'IT', 'x': np.random.randn(25), 'y': 1}
        for _i in range(10)
    )

    enriched = backend.adaptive_v142.enrich(rows)
    assert len(enriched[0]["x"]) > 25 # Should have ranks and regime added

def test_metrics_invariants():
    y = np.array([1, 0, 1, 0])
    p = np.array([0.9, 0.1, 0.8, 0.2])
    m = backend.championship.metrics(y, p)
    assert 0 <= m["brier"] <= 1
    assert m["accuracy"] == 1.0
    assert m["roc_auc"] == 1.0

    # Test with NaN/Inf (should be handled by clip or nan_to_num in callers, but let's check function behavior)
    p_bad = np.array([np.nan, np.inf, -np.inf, 0.5])
    # The function itself might fail if not guarded, but callers usually guard.
    # backend.championship.metrics clips p.
    # Wait, championship.metrics doesn't handle NaN, it just clips.
    # np.clip(np.nan) is still nan.
    # Let's see if it crashes.
    with pytest.raises((ValueError, TypeError)):
        backend.championship.metrics(y, p_bad)
