import hashlib
import io

import pytest
from reportlab.pdfgen import canvas

from backend import evidence_v162, official_v16, security_v20
from backend.filing_metadata import inspect_document, inspect_pages


@pytest.mark.parametrize(('symbol', 'name', 'ticker'), [
    ('HDFCBANK.NS', 'HDFC Bank Limited', 'HDFCBANK'),
    ('RELIANCE.NS', 'Reliance Industries Limited', 'RELIANCE'),
    ('TCS.NS', 'Tata Consultancy Services Limited', 'TCS'),
])
def test_document_identity_requires_name_and_labeled_symbol(symbol, name, ticker):
    result = inspect_pages(symbol, [f'{name}\nSymbol: {ticker}\nJanuary 17, 2026\nquarter ended December 31, 2025'])
    assert result['company_identity_verified']
    assert result['identity_verification_scope'] == 'document_statement_only'
    assert result['document_date'] == '2026-01-17'
    assert result['reporting_period_end'] == '2025-12-31'
    assert result['publication_date'] is None and not result['publication_date_verified']


@pytest.mark.parametrize(('text', 'status'), [
    ('Reliance Industries Limited\nSymbol: RELIANCE', 'mismatch'),
    ('HDFC Bank Limited\nReliance Industries Limited\nSymbol: HDFCBANK', 'conflicting'),
    ('HDFC Bank Limited\nSymbol: TCS', 'conflicting'),
    ('Symbol: HDFCBANK', 'unverified'),
    ('HDFC Bank Limited', 'unverified'),
    ('HDFC Bank Limited\nSymbol: OTHER', 'unverified'),
])
def test_missing_wrong_or_conflicting_identity_abstains(text, status):
    result = inspect_pages('HDFCBANK.NS', [text])
    assert result['identity_status'] == status
    assert not result['company_identity_verified']


def test_conflicting_cover_dates_abstain():
    result = inspect_pages('TCS.NS', ['Tata Consultancy Services Limited\nSymbol - TCS\nApril 9, 2026\nApril 10, 2026'])
    assert result['document_date'] is None and result['document_date_status'] == 'conflicting'
    assert not result['publication_date_verified']


def test_future_reporting_period_is_not_verified():
    result = inspect_pages('TCS.NS', ['Tata Consultancy Services Limited\nSymbol - TCS\nApril 9, 2026\nquarter ended June 30, 2026'])
    assert result['reporting_period_status'] == 'conflicting'
    assert result['reporting_period_end'] is None


def test_metadata_requires_intact_original_bytes(tmp_path):
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    pdf.drawString(30, 700, 'HDFC Bank Limited')
    pdf.drawString(30, 680, 'Symbol: HDFCBANK')
    pdf.save()
    raw = stream.getvalue()
    path = tmp_path / 'filing.pdf'
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    assert inspect_document(path, digest, 'HDFCBANK.NS')['company_identity_verified']
    path.write_bytes(raw + b'altered')
    assert inspect_document(path, digest, 'HDFCBANK.NS') is None


def test_unknown_symbol_or_empty_page_stays_unverified():
    assert not inspect_pages('HDFCBANK.NS', [])['company_identity_verified']
    assert not inspect_pages('UNKNOWN', ['HDFC Bank Limited Symbol: HDFCBANK'])['company_identity_verified']


@pytest.mark.parametrize(('issuer', 'url', 'expected'), [
    ('HDFC Bank Limited', 'https://www.nseindia.com/report.pdf', True),
    ('Reliance Industries Limited', 'https://www.nseindia.com/report.pdf', False),
    ('HDFC Bank Limited', 'https://evil.example/report.pdf', False),
])
def test_verified_collection_excludes_wrong_issuer_and_untrusted_url(tmp_path, monkeypatch, issuer, url, expected):
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    pdf.drawString(30, 740, issuer)
    pdf.drawString(30, 720, 'Symbol: HDFCBANK')
    text = 'Revenue increased in the financial quarter.'
    pdf.drawString(30, 700, text)
    pdf.save()
    raw = stream.getvalue()
    sha = hashlib.sha256(raw).hexdigest()
    (tmp_path / (sha + '.pdf')).write_bytes(raw)
    monkeypatch.setattr(evidence_v162, 'STORE', tmp_path)
    monkeypatch.setattr(security_v20, 'STORE', tmp_path)
    row = {'id': 'p1', 'page': 1, 'text': text, 'status': 'screened',
           'sha256': sha, 'url': url, 'publisher': 'Fixture'}
    monkeypatch.setattr(evidence_v162, 'retrieve', lambda *args, **kwargs: [row])
    result = evidence_v162.collect_verified('HDFCBANK.NS')
    assert bool(result) is expected
    if expected:
        assert result[0]['company_identity_verified']
        assert not result[0]['publication_date_verified']


def test_citation_verification_rejects_untrusted_document_source(tmp_path, monkeypatch):
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    text = 'Revenue increased in the financial quarter.'
    pdf.drawString(30, 700, text)
    pdf.save()
    raw = stream.getvalue()
    sha = hashlib.sha256(raw).hexdigest()
    (tmp_path / (sha + '.pdf')).write_bytes(raw)
    monkeypatch.setattr(official_v16, 'STORE', tmp_path)
    monkeypatch.setattr(official_v16, 'DB', tmp_path / 'evidence.sqlite3')
    monkeypatch.setattr(evidence_v162, 'STORE', tmp_path)
    monkeypatch.setattr(security_v20, 'STORE', tmp_path)
    with official_v16.db() as conn:
        conn.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?,?)',
                     ('doc', 'HDFCBANK.NS', 'https://evil.example/report.pdf', 'Unknown', sha,
                      '2026-01-01T00:00:00+00:00', 1, 0))
        conn.execute('INSERT INTO passages VALUES(?,?,?,?,?,?,?)', ('p1', 'doc', 1, text, '[]', 'screened', '[]'))
    result = official_v16.verify(official_v16.VerifyRequest(passage_id='p1', quotation=text))
    assert result['quotation_verified'] and result['original_page_verified']
    assert not result['source_allowlisted'] and not result['usable']
