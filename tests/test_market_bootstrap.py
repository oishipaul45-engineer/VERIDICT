import sqlite3

import httpx

from backend import market
from backend.market import UNIVERSE


def test_render_startup_schedules_background_refresh(monkeypatch):
    from backend import main

    started = []
    class Thread:
        def __init__(self, *, target, name, daemon):
            assert callable(target) and daemon and name == "market-bootstrap"

        def start(self):
            started.append(True)

        def is_alive(self):
            return True

    monkeypatch.setattr(main, "_workers", {})
    monkeypatch.setattr(main.threading, "Thread", Thread)
    monkeypatch.delenv("RENDER", raising=False)
    main.bootstrap_market_on_render()
    assert not started
    monkeypatch.setenv("RENDER", "true")
    main.bootstrap_market_on_render()
    assert started == [True]
    main.bootstrap_market_on_render()
    assert started == [True]


def test_cli_bootstraps_every_expanded_symbol_without_network(tmp_path, monkeypatch, capsys):
    database = tmp_path / "fresh-market.sqlite3"
    monkeypatch.setattr(market, "DB", database)
    requested = []

    class Response:
        def __init__(self, url):
            self.url = url

        def raise_for_status(self):
            pass

        def json(self):
            return {"chart": {"result": [{
                "timestamp": [1700000000, 1700086400],
                "indicators": {"quote": [{"close": [100, 101], "volume": [1, 2]}],
                               "adjclose": [{"adjclose": [100, 101]}]}
            }]}}

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url, **kwargs):
            requested.append(url.rsplit("/", 1)[-1])
            return Response(url)

    monkeypatch.setattr(httpx, "Client", Client)
    market.main()
    capsys.readouterr()

    assert len(UNIVERSE) == 153
    assert set(requested) == set(UNIVERSE)
    with sqlite3.connect(database) as connection:
        symbols = {row[0] for row in connection.execute("SELECT symbol FROM sources")}
        count = connection.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
    assert symbols == set(UNIVERSE)
    assert "^NSEI" in symbols
    assert count == 2 * len(UNIVERSE)
