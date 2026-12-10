import hashlib
import io
import json
import re
import sqlite3
import unicodedata
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from pypdf import PdfReader
from rank_bm25 import BM25Okapi

from backend.hybrid_security import inspect
from backend.market import UNIVERSE

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "official_evidence"
STORE.mkdir(parents=True, exist_ok=True)

DB = STORE / "evidence.sqlite3"

router = APIRouter(
    prefix="/api/official-v16",
    tags=["Official Financial Evidence"]
)

HOSTS = {
    "nseindia.com": "National Stock Exchange",
    "www.nseindia.com": "National Stock Exchange",
    "nsearchives.nseindia.com": "NSE Archives",
    "archives.nseindia.com": "NSE Archives",
    "bseindia.com": "Bombay Stock Exchange",
    "www.bseindia.com": "Bombay Stock Exchange",
    "www.rbi.org.in": "Reserve Bank of India",
    "rbi.org.in": "Reserve Bank of India",
    "rbidocs.rbi.org.in": "Reserve Bank of India",
    "www.sebi.gov.in": "SEBI",
    "sebi.gov.in": "SEBI"
}

MAX_BYTES = 20 * 1024 * 1024

KEYWORDS = {
    "revenue": r"\brevenue\b|\btotal income\b",
    "profit": r"\bnet profit\b|\bprofit after tax\b|\bPAT\b",
    "eps": r"\bearnings per share\b|\bEPS\b",
    "debt": r"\bborrowings\b|\btotal debt\b",
    "margin": r"\boperating margin\b|\bEBITDA\b",
    "asset_quality": r"\bGNPA\b|\bNNPA\b|\bnon.performing assets\b",
    "capital": r"\bcapital adequacy\b|\bCET1\b",
    "monetary_policy": r"\brepo rate\b|\bmonetary policy\b",
    "risk": r"\brisk factors\b|\bcontingent liabilities\b"
}

def now():
    return datetime.now(UTC).isoformat()

def normalize(text):
    return " ".join(
        unicodedata.normalize("NFKC", text).split()
    )

def db():
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row

    conn.executescript("""
        CREATE TABLE IF NOT EXISTS documents(
            id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            url TEXT NOT NULL,
            publisher TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            retrieved_at TEXT NOT NULL,
            pages INTEGER NOT NULL,
            publication_verified INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS passages(
            id TEXT PRIMARY KEY,
            document_id TEXT NOT NULL,
            page INTEGER NOT NULL,
            text TEXT NOT NULL,
            topics TEXT NOT NULL,
            status TEXT NOT NULL,
            flags TEXT NOT NULL
        );
    """)

    return conn

def validate_url(url):
    parsed = urlsplit(url)

    if (
        parsed.scheme != "https"
        or parsed.hostname not in HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None,443)
        or "\\" in url
        or any(ord(c) < 32 or c.isspace() for c in url)
    ):
        raise ValueError("Source is not on the official HTTPS allowlist")

    return HOSTS[parsed.hostname]

def fetch_pdf(url):
    publisher = validate_url(url)

    with httpx.Client(
        timeout=35,
        follow_redirects=False,
        trust_env=False,
        headers={
            "User-Agent": "VERIDICT Educational Research/1.0",
            "Accept": "application/pdf"
        }
    ) as client, client.stream("GET",url) as response:

        if response.status_code != 200:
            raise RuntimeError(
                "Official source returned HTTP "
                + str(response.status_code)
            )

        raw = bytearray()

        for chunk in response.iter_bytes():
            raw.extend(chunk)

            if len(raw) > MAX_BYTES:
                raise RuntimeError("Document exceeds 20 MB")

    if not raw.startswith(b"%PDF-"):
        raise RuntimeError("Source did not return a PDF")

    return bytes(raw),publisher

def topics(text):
    return [
        name for name,pattern in KEYWORDS.items()
        if re.search(pattern,text,re.IGNORECASE)
    ]

def chunks(text,size=1400,overlap=200):
    text = normalize(text)

    for start in range(0,len(text),size-overlap):
        part = text[start:start+size]

        if len(part) >= 50:
            yield part

def screen_passage(text):
    try:
        result = inspect(text)

        status = result.get(
            "status","security_review_required"
        )

        if status == "pending_verification":
            return "screened",result.get("flags",[])

        return "quarantined",result.get("flags",[])

    except Exception:
        return "quarantined",["security_check_failed"]

class ImportRequest(BaseModel):
    symbol: str
    url: str = Field(min_length=10,max_length=2000)

class SearchRequest(BaseModel):
    symbol: str
    query: str = Field(min_length=2,max_length=500)
    limit: int = Field(default=8,ge=1,le=20)

class VerifyRequest(BaseModel):
    passage_id: str
    quotation: str = Field(min_length=12,max_length=1400)


def recent_document(symbol, url):
    """Reuse a recent intact document; retry retrieval when missing or stale."""
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE symbol=? AND url=? ORDER BY retrieved_at DESC LIMIT 1",
            (symbol, url),
        ).fetchone()
    if not row:
        return None
    try:
        age = datetime.now(UTC) - datetime.fromisoformat(row["retrieved_at"])
        sha = row["sha256"]
        if not timedelta(0) <= age < timedelta(hours=24) or not re.fullmatch(r"[a-f0-9]{64}", sha):
            return None
        path = STORE / (sha + ".pdf")
        if path.stat().st_size > MAX_BYTES or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            return None
    except (OSError, TypeError, ValueError, OverflowError):
        return None
    return dict(row)

@router.post("/import")
def import_document(body: ImportRequest):

    symbol = body.symbol.upper()

    if symbol not in UNIVERSE:
        raise HTTPException(400,"Unknown market symbol")

    try:
        validate_url(body.url)
        cached = recent_document(symbol, body.url)
        if cached:
            return {"status": "already_indexed", "document": cached}
        raw,publisher = fetch_pdf(body.url)
    except (httpx.HTTPError, ValueError, RuntimeError, OSError):
        raise HTTPException(422,"Official source retrieval failed or was rejected") from None

    sha = hashlib.sha256(raw).hexdigest()

    doc_id = hashlib.sha256(
        (symbol + body.url + sha).encode()
    ).hexdigest()[:24]

    with db() as conn:
        existing = conn.execute(
            "SELECT * FROM documents WHERE id=?",
            (doc_id,)
        ).fetchone()

    if existing:
        stored = STORE / (sha + ".pdf")
        if (not stored.is_file() or stored.stat().st_size > MAX_BYTES
                or hashlib.sha256(stored.read_bytes()).hexdigest() != sha):
            stored.write_bytes(raw)
        return {
            "status":"already_indexed",
            "document":dict(existing)
        }

    try:
        reader = PdfReader(io.BytesIO(raw))

        if reader.is_encrypted:
            raise RuntimeError("Encrypted PDF unsupported")

        if len(reader.pages) > 200:
            raise RuntimeError("PDF exceeds 200-page limit")

        candidates = []

        for number,page in enumerate(reader.pages,1):
            text = page.extract_text() or ""

            for index,part in enumerate(chunks(text),1):
                found = topics(part)

                if found:
                    candidates.append((
                        number,index,part,found
                    ))

    except Exception:
        raise HTTPException(
            422,"PDF extraction failed"
        ) from None

    if not candidates:
        raise HTTPException(
            422,"No extractable financial passages found"
        )

    # Bound semantic screening workload.
    candidates = candidates[:24]

    records = []

    for number,index,part,found in candidates:

        status,flags = screen_passage(part)

        pid = f"OFF-{doc_id}-P{number}-{index}"

        records.append((
            pid,
            doc_id,
            number,
            part,
            json.dumps(found),
            status,
            json.dumps(flags)
        ))

    (STORE/(sha+".pdf")).write_bytes(raw)

    with db() as conn:
        conn.execute("""
            INSERT INTO documents
            VALUES(?,?,?,?,?,?,?,?)
        """,(
            doc_id,symbol,body.url,publisher,
            sha,now(),len(reader.pages),0
        ))

        conn.executemany("""
            INSERT INTO passages
            VALUES(?,?,?,?,?,?,?)
        """,records)

    return {
        "status":"indexed",
        "document_id":doc_id,
        "publisher":publisher,
        "source_url":body.url,
        "sha256":sha,
        "pages":len(reader.pages),
        "screened":sum(
            r[5]=="screened" for r in records
        ),
        "quarantined":sum(
            r[5]=="quarantined" for r in records
        ),
        "publication_date_verified":False,
        "company_identity_verified":False,
        "historical_training_eligible":False,
        "forecast_changed":False
    }

def retrieve(symbol,query,limit=8):

    with db() as conn:
        rows = [
            dict(r) for r in conn.execute("""
                SELECT p.*,d.symbol,d.url,d.publisher,
                       d.sha256,d.retrieved_at
                FROM passages p
                JOIN documents d
                ON d.id=p.document_id
                WHERE d.symbol=?
                AND p.status='screened'
            """,(symbol,))
        ]

    if not rows:
        return []

    corpus = [
        re.findall(r"\w+",r["text"].lower())
        for r in rows
    ]

    engine = BM25Okapi(corpus)

    scores = engine.get_scores(
        re.findall(r"\w+",query.lower())
    )

    order = sorted(
        range(len(rows)),
        key=lambda i:scores[i],
        reverse=True
    )

    results = []

    for i in order[:limit]:
        r = rows[i]

        r["locator"] = "Page "+str(r["page"])
        r["filename"] = r["publisher"]+" filing"
        r["source_status"] = "official_host_retrieved"
        r["topics"] = json.loads(r["topics"])
        r["publication_date_verified"] = False
        r["company_identity_verified"] = False
        r["historical_training_eligible"] = False

        results.append(r)

    return results

@router.post("/search")
def search(body: SearchRequest):
    return {
        "symbol":body.symbol,
        "evidence":retrieve(
            body.symbol.upper(),
            body.query,
            body.limit
        )
    }

@router.post("/verify")
def verify(body: VerifyRequest):

    with db() as conn:
        row = conn.execute("""
            SELECT p.*,d.url,d.sha256,d.symbol
            FROM passages p
            JOIN documents d
            ON p.document_id=d.id
            WHERE p.id=?
        """,(body.passage_id,)).fetchone()

    if not row:
        raise HTTPException(404,"Passage not found")

    from backend.evidence_v162 import verify_passage
    from backend.filing_metadata import inspect_document
    from backend.security_v20 import document_check

    passage = verify_passage(dict(row))
    document = document_check(row["sha256"])
    integrity = passage["document_hash_verified"]
    try:
        validate_url(row["url"])
        source_allowed = True
    except (TypeError, ValueError):
        source_allowed = False
    metadata = inspect_document(STORE / (row["sha256"] + ".pdf"), row["sha256"], row["symbol"]) if integrity else None
    identity_consistent = bool(metadata and metadata["identity_status"] not in ("conflicting", "mismatch"))

    exact = (
        bool(normalize(body.quotation)) and normalize(body.quotation)
        in normalize(row["text"])
    )

    return {
        "passage_id":body.passage_id,
        "quotation_verified":exact and passage["original_page_verified"] and integrity,
        "document_integrity_verified":integrity,
        "source_url":row["url"],
        "source_allowlisted":source_allowed,
        "page":row["page"],
        "security_status":row["status"],
        "original_page_verified":passage["original_page_verified"],
        "document_security_status":document["status"],
        "usable":(
            exact and passage["usable"] and document["usable"] and source_allowed and identity_consistent
        ),
        "semantic_entailment_verified":False,
        "publication_date_verified":False,
        "company_identity_verified":bool(metadata and metadata["company_identity_verified"]),
        "identity_verification_scope":"document_statement_only",
        "document_date":metadata["document_date"] if metadata else None,
        "reporting_period_end":metadata["reporting_period_end"] if metadata else None
    }

@router.get("/status")
def status():

    with db() as conn:
        docs = conn.execute(
            "SELECT COUNT(*) FROM documents"
        ).fetchone()[0]

        screened = conn.execute("""
            SELECT COUNT(*) FROM passages
            WHERE status='screened'
        """).fetchone()[0]

        blocked = conn.execute("""
            SELECT COUNT(*) FROM passages
            WHERE status='quarantined'
        """).fetchone()[0]

    return {
        "status":"online",
        "documents":docs,
        "screened_passages":screened,
        "quarantined_passages":blocked,
        "approved_hosts":list(HOSTS),
        "historical_training_records":0,
        "production_forecast_changed":False
    }

@router.get("/self-test")
def self_test():

    cases = [
        ("https://www.rbi.org.in/test.pdf",True),
        ("https://nsearchives.nseindia.com/test.pdf",True),
        ("https://www.bseindia.com/test.pdf",True),
        ("https://www.rbi.org.in.evil.example/a.pdf",False),
        ("http://www.rbi.org.in/a.pdf",False),
        ("https://www.rbi.org.in@evil.example/a.pdf",False),
        ("https://127.0.0.1/a.pdf",False),
        ("https://www.rbi.org.in:8080/a.pdf",False),
        ("file:///C:/Windows/test.pdf",False)
    ]

    results = []

    for url,expected in cases:
        try:
            validate_url(url)
            actual = True
        except (ValueError, TypeError):
            actual = False

        results.append({
            "url":url,
            "expected":expected,
            "actual":actual,
            "passed":expected==actual
        })

    return {
        "passed":sum(r["passed"] for r in results),
        "total":len(results),
        "tests":results,
        "scope":"URL allowlist regression only"
    }
