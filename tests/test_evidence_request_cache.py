import hashlib
import io

from reportlab.pdfgen import canvas

from backend import evidence_v162, security_v20


def test_verified_retrieval_parses_each_document_once_per_request(tmp_path, monkeypatch):
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    text = 'Revenue increased during the reported financial quarter.'
    pdf.drawString(40, 700, text)
    pdf.save()
    raw = stream.getvalue()
    sha = hashlib.sha256(raw).hexdigest()
    (tmp_path / (sha + '.pdf')).write_bytes(raw)
    rows = [
        {'id': 'one', 'page': 1, 'text': text, 'status': 'screened', 'sha256': sha,
         'url': 'https://www.nseindia.com/report.pdf', 'publisher': 'Fixture'},
        {'id': 'two', 'page': 1, 'text': 'Revenue increased during the reported financial', 'status': 'screened',
         'sha256': sha, 'url': 'https://www.nseindia.com/report.pdf', 'publisher': 'Fixture'},
        {'id': 'fake', 'page': 1, 'text': 'Revenue doubled during the financial quarter.', 'status': 'screened',
         'sha256': sha, 'url': 'https://www.nseindia.com/report.pdf', 'publisher': 'Fixture'},
    ]
    monkeypatch.setattr(evidence_v162, 'STORE', tmp_path)
    monkeypatch.setattr(security_v20, 'STORE', tmp_path)
    monkeypatch.setattr(evidence_v162, 'retrieve', lambda *args, **kwargs: rows)
    original_reader = evidence_v162.PdfReader
    calls = []
    def counted_reader(*args, **kwargs):
        calls.append(1)
        return original_reader(*args, **kwargs)
    monkeypatch.setattr(evidence_v162, 'PdfReader', counted_reader)
    assert [row['id'] for row in evidence_v162.collect_verified('HDFCBANK.NS')] == ['one', 'two']
    assert len(calls) == 1
    evidence_v162.collect_verified('HDFCBANK.NS')
    assert len(calls) == 2


def test_oversized_original_is_not_read(tmp_path, monkeypatch):
    path = tmp_path / ('a' * 64 + '.pdf')
    path.write_bytes(b'oversized')
    monkeypatch.setattr(evidence_v162, 'STORE', tmp_path)
    monkeypatch.setattr(evidence_v162.official_v16, 'MAX_BYTES', 4)
    row = {'id': 'one', 'page': 1, 'text': 'Revenue increased.', 'status': 'screened', 'sha256': 'a' * 64}
    assert not evidence_v162.verify_passage(row)['usable']
