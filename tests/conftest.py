"""Keep security audit writes isolated from local research data during tests."""
import pytest


@pytest.fixture(autouse=True)
def isolated_sentinel_audit(tmp_path, monkeypatch):
    from backend.security import sentinel
    monkeypatch.setattr(sentinel, "DB", tmp_path / "sentinel.sqlite3")
