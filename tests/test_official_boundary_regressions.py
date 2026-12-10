import pytest
from fastapi import HTTPException

from backend import official_v16 as official


@pytest.mark.parametrize("url", [
    "https://@www.rbi.org.in/report.pdf",
    "https://www.rbi.org.in/hidden\npath.pdf",
    "https://www.rbi.org.in/path\\report.pdf",
    "https://www.rbi.org.in:444/report.pdf",
    "https://www.rbi.org.in.evil.example/report.pdf",
])
def test_import_allowlist_rejects_ambiguous_urls(url):
    with pytest.raises(ValueError):
        official.validate_url(url)


def test_import_does_not_disclose_provider_exception(monkeypatch):
    def unavailable(_url):
        raise RuntimeError("private provider detail")

    monkeypatch.setattr(official, "fetch_pdf", unavailable)
    body = official.ImportRequest(symbol="HDFCBANK.NS", url="https://www.rbi.org.in/a.pdf")
    with pytest.raises(HTTPException) as exc:
        official.import_document(body)
    assert exc.value.status_code == 422
    assert "private provider detail" not in exc.value.detail
