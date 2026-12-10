import asyncio
import base64
import io

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from backend import (
    browser_auth,
    evidence_v162,
    main,
    official_bootstrap,
    official_v16,
    security_v20,
)
from backend.request_limits import (
    DEFAULT_BODY_LIMIT,
    INSPECTION_BODY_LIMIT,
    UPLOAD_BODY_LIMIT,
    RequestBodyLimit,
)


def asgi_request(path, chunks, headers=()):
    invoked = []
    messages = []
    async def endpoint(scope, receive, send):
        invoked.append((await receive())["body"])
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})
    queue = [{"type": "http.request", "body": chunk, "more_body": i < len(chunks)-1} for i, chunk in enumerate(chunks)]
    async def receive():
        return queue.pop(0) if queue else {"type": "http.disconnect"}
    async def send(message):
        messages.append(message)
    scope = {"type": "http", "method": "POST", "path": path, "headers": list(headers)}
    asyncio.run(RequestBodyLimit(endpoint)(scope, receive, send))
    return invoked, messages[0]["status"]


def test_asgi_limits_actual_chunked_bytes_and_content_length():
    called, status = asgi_request("/api/core/sentinel", [b"x" * (DEFAULT_BODY_LIMIT // 2), b"x" * (DEFAULT_BODY_LIMIT // 2 + 1)])
    assert status == 413 and not called
    called, status = asgi_request("/api/core/sentinel", [b"x" * (DEFAULT_BODY_LIMIT + 1)], [(b"content-length", b"1")])
    assert status == 413 and not called
    called, status = asgi_request("/api/core/sentinel", [b"ok"], [(b"content-length", str(DEFAULT_BODY_LIMIT + 1).encode())])
    assert status == 413 and not called
    called, status = asgi_request("/api/core/sentinel", [b"a", b"b"])
    assert status == 204 and called == [b"ab"]


def test_document_routes_have_distinct_body_limits(monkeypatch):
    monkeypatch.setenv("VERIDICT_RESOURCE_API_KEY", "test-key")
    payload = b"x" * (INSPECTION_BODY_LIMIT + 1)
    assert asgi_request("/api/evidence/inspect-document", [payload])[1] == 413
    assert asgi_request("/api/evidence/upload", [payload])[1] == 413
    auth = [(b"authorization", b"Bearer test-key")]
    assert asgi_request("/api/evidence/upload", [payload], auth)[1] == 204
    assert asgi_request("/api/evidence/upload", [b""], auth + [(b"content-length", str(UPLOAD_BODY_LIMIT + 1).encode())])[1] == 413


def test_full_app_limits_precede_json_and_auth(monkeypatch):
    browser_auth._rates.clear()
    monkeypatch.setenv("VERIDICT_RESOURCE_API_KEY", "test-key")
    client = TestClient(main.app)
    assert client.post("/api/auth/login", content=b"x" * (DEFAULT_BODY_LIMIT + 1)).status_code == 413
    assert client.post("/api/core/sentinel", content=b"x" * (DEFAULT_BODY_LIMIT + 1)).status_code == 413
    assert client.post("/api/evidence/upload", json={}, headers={"Authorization": "Bearer test-key"}).status_code == 422
    assert client.post("/api/evidence/upload", json={}).status_code == 401
    body = {"symbol": "HDFCBANK.NS", "filename": "a.txt", "source": "test", "content_base64": base64.b64encode(b"revenue test").decode()}
    assert client.post("/api/evidence/inspect-document", json=body).status_code == 200


def test_bootstrap_uses_secure_ingestion_and_continues_on_failure(monkeypatch):
    calls = []
    def importer(body):
        calls.append((body.symbol, body.url))
        if len(calls) == 1:
            raise OSError("offline")
        return {"status": "indexed"}
    monkeypatch.setattr(official_bootstrap, "import_document", importer)
    results = official_bootstrap.refresh_manifest()
    assert results[0]["status"] == "unavailable" and len(results) == len(official_bootstrap.MANIFEST)
    assert all(official_v16.validate_url(url) for _, url in calls)


def test_curated_filing_goes_through_integrity_and_citation_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(official_v16, "STORE", tmp_path)
    monkeypatch.setattr(official_v16, "DB", tmp_path / "official.sqlite")
    monkeypatch.setattr(evidence_v162, "STORE", tmp_path)
    monkeypatch.setattr(security_v20, "STORE", tmp_path)
    text = "Revenue and net profit increased in the financial results for the quarter. " * 3
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    pdf.drawString(40, 700, text)
    pdf.save()
    monkeypatch.setattr(official_v16, "fetch_pdf", lambda url: (stream.getvalue(), "NSE Archives"))
    monkeypatch.setattr(official_v16, "inspect", lambda text: {"status": "pending_verification", "flags": []})
    body = official_v16.ImportRequest(symbol=official_bootstrap.MANIFEST[0][0], url=official_bootstrap.MANIFEST[0][1])
    result = official_v16.import_document(body)
    assert result["status"] == "indexed" and result["screened"] > 0
    assert not result["publication_date_verified"] and not result["company_identity_verified"]
    passages = official_v16.retrieve(body.symbol, "revenue")
    assert passages and not passages[0]["publication_date_verified"]
    proof = official_v16.verify(official_v16.VerifyRequest(passage_id=passages[0]["id"], quotation=passages[0]["text"][:40]))
    assert proof["document_integrity_verified"] and proof["quotation_verified"] and proof["usable"]
    (tmp_path / (result["sha256"] + ".pdf")).write_bytes(b"tampered")
    proof = official_v16.verify(official_v16.VerifyRequest(passage_id=passages[0]["id"], quotation=passages[0]["text"][:40]))
    assert not proof["usable"] and not proof["document_integrity_verified"]


def test_worker_start_is_deduplicated_and_nonblocking(monkeypatch):
    started = []
    class Thread:
        def __init__(self, *, target, name, daemon):
            assert callable(target) and daemon
            self.name = name
        def start(self):
            started.append(self.name)
        def is_alive(self):
            return True
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setattr(main, "_workers", {})
    monkeypatch.setattr(main.threading, "Thread", Thread)
    main.bootstrap_market_on_render()
    main.bootstrap_evidence_on_render()
    main.bootstrap_market_on_render()
    main.bootstrap_evidence_on_render()
    assert started == ["market-bootstrap", "evidence-bootstrap"]


def test_retry_only_transient_quarantine_and_restore_original(tmp_path, monkeypatch):
    import hashlib
    import json
    monkeypatch.setattr(official_v16, "STORE", tmp_path)
    monkeypatch.setattr(official_v16, "DB", tmp_path / "official.sqlite")
    monkeypatch.setattr(evidence_v162, "STORE", tmp_path)
    monkeypatch.setattr(security_v20, "STORE", tmp_path)
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    pdf.drawString(40, 700, "Revenue and profit for this quarter are described in these financial results.")
    pdf.save()
    raw = stream.getvalue()
    monkeypatch.setattr(official_v16, "fetch_pdf", lambda url: (raw, "NSE Archives"))
    monkeypatch.setattr(official_v16, "inspect", lambda _: {"status": "security_review_required", "flags": ["semantic_analysis_unavailable"]})
    body = official_v16.ImportRequest(symbol=official_bootstrap.MANIFEST[0][0], url=official_bootstrap.MANIFEST[0][1])
    result = official_v16.import_document(body)
    assert result["screened"] == 0 and result["quarantined"] > 0
    assert official_v16.retrieve(body.symbol, "revenue") == []
    path = tmp_path / (hashlib.sha256(raw).hexdigest() + ".pdf")
    path.write_bytes(b"tampered")
    existing = official_v16.import_document(body)
    assert existing["status"] == "already_indexed" and path.read_bytes() == raw
    monkeypatch.setattr(official_bootstrap, "screen_passage", lambda _: ("screened", []))
    official_bootstrap.retry_transient_screening(existing["document"])
    assert len(official_v16.retrieve(body.symbol, "revenue")) == 1
    with official_v16.db() as conn:
        conn.execute("UPDATE passages SET status='quarantined', flags=?", (json.dumps(["instruction_override"]),))
    official_bootstrap.retry_transient_screening(existing["document"])
    assert official_v16.retrieve(body.symbol, "revenue") == []


def test_startup_continues_if_a_background_worker_cannot_start(monkeypatch):
    def fail():
        raise RuntimeError("thread unavailable")
    monkeypatch.setattr(main, "bootstrap_market_on_render", fail)
    monkeypatch.setattr(main, "bootstrap_evidence_on_render", lambda: None)
    with TestClient(main.app) as client:
        assert client.get("/health").status_code == 200
