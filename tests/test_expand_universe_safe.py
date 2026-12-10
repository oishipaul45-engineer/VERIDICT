import importlib
import json
import sqlite3
from pathlib import Path

import pytest

from backend import expand_universe


def test_import_does_not_download_or_write(monkeypatch):
    from backend import market
    def forbidden(*args, **kwargs):
        pytest.fail('Import must not perform network or filesystem writes')
    with monkeypatch.context() as patch:
        patch.setattr(market, 'fetch', forbidden)
        patch.setattr(sqlite3, 'connect', forbidden)
        patch.setattr(Path, 'write_text', forbidden)
        importlib.reload(expand_universe)
    importlib.reload(expand_universe)


def test_download_rejects_insufficient_history_and_redacts_error(monkeypatch):
    monkeypatch.setattr(expand_universe, 'fetch', lambda symbol: ([], 'source', 'timestamp'))
    result = expand_universe.download(('A.NS', 'Energy'))
    assert result['symbol'] == 'A.NS' and 'error' in result
    def fail(symbol):
        raise RuntimeError('sensitive provider response')
    monkeypatch.setattr(expand_universe, 'fetch', fail)
    assert 'sensitive provider response' not in expand_universe.download(('A.NS', 'Energy'))['error']


def test_run_preserves_labels_and_records_partial_provider_failure(tmp_path, monkeypatch):
    db = tmp_path / 'market.sqlite'
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE prices(symbol TEXT, ts INTEGER, close REAL, adjusted REAL, volume INTEGER, PRIMARY KEY(symbol,ts))')
        conn.execute('CREATE TABLE sources(symbol TEXT PRIMARY KEY, sector TEXT, url TEXT, fetched_at TEXT)')
    monkeypatch.setattr(expand_universe, 'DB', db)
    monkeypatch.setattr(expand_universe, 'OUTPUT', tmp_path / 'report.json')
    monkeypatch.setattr(expand_universe, 'universe', {'A.NS': 'New sector', 'B.NS': 'Energy'})
    monkeypatch.setattr(expand_universe, 'UNIVERSE', {'A.NS': 'Existing sector'})
    def fetch(symbol):
        if symbol == 'B.NS':
            raise OSError('offline')
        return ([(symbol, i, 100., 100., 1) for i in range(120)], 'https://example.org', 'timestamp')
    monkeypatch.setattr(expand_universe, 'fetch', fetch)
    report = expand_universe.run()
    assert (report['requested'], report['verified'], report['unavailable']) == (2, 1, 1)
    assert json.loads((tmp_path / 'report.json').read_text()) == report
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT sector FROM sources WHERE symbol=?', ('A.NS',)).fetchone() == ('Existing sector',)
        assert conn.execute('SELECT COUNT(*) FROM prices').fetchone()[0] == 120
    assert report['production_model_changed'] is False
