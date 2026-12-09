import re
import json
import base64
import unicodedata

from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.studio import connect, now, digest, extract, RULES
from backend.security.sentinel import RULES as SECURITY_RULES
from backend.market import UNIVERSE
from backend.research import company
from rank_bm25 import BM25Okapi

router = APIRouter(prefix="/api/evidence")

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "outputs" / "evidence"
STORE.mkdir(parents=True, exist_ok=True)


def db():
    c = connect()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS evidence_documents(
        id TEXT PRIMARY KEY,
        symbol TEXT NOT NULL,
        filename TEXT NOT NULL,
        source TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS evidence_passages(
        id TEXT PRIMARY KEY,
        document_id TEXT NOT NULL,
        locator TEXT NOT NULL,
        text TEXT NOT NULL,
        status TEXT NOT NULL,
        flags TEXT NOT NULL
    );
    """)
    return c


def validate_symbol(symbol):
    if symbol not in UNIVERSE or symbol == "^NSEI":
        raise HTTPException(400, "Unknown company")


def normalize(text):
    return " ".join(
        unicodedata.normalize("NFKC", text).split()
    )


def security_flags(text):
    normalized = unicodedata.normalize("NFKC", text)

    hidden = any(
        unicodedata.category(ch) == "Cf"
        for ch in normalized
    )

    clean = "".join(
        ch for ch in normalized
        if unicodedata.category(ch) != "Cf"
    )

    flags = [
        name for name, pattern in
        {**SECURITY_RULES, **RULES}.items()
        if re.search(pattern, clean, re.I)
    ]

    if hidden:
        flags.append("hidden_format_characters")

    return sorted(set(flags))


class Document(BaseModel):
    symbol: str
    filename: str = Field(min_length=1, max_length=250)
    source: str = Field(min_length=1, max_length=2000)
    content_base64: str = Field(max_length=28000000)


@router.post("/upload")
def upload(body: Document):
    validate_symbol(body.symbol)

    filename = Path(body.filename).name
    suffix = Path(filename).suffix.lower()

    if suffix not in (
        ".pdf", ".txt", ".md", ".csv", ".json", ".xlsx"
    ):
        raise HTTPException(400, "Unsupported document type")

    try:
        raw = base64.b64decode(
            body.content_base64,
            validate=True
        )
    except Exception:
        raise HTTPException(400, "Invalid file encoding")

    if not raw or len(raw) > 20*1024*1024:
        raise HTTPException(400, "File must be below 20 MB")

    sha = digest(raw)

    doc_id = "DOC-" + digest(
        (body.symbol + sha + body.source).encode()
    )[:20]

    try:
        passages = list(extract(filename, raw))
    except Exception:
        raise HTTPException(422, "Document extraction failed")

    if not passages:
        raise HTTPException(422, "No extractable document text")

    if len(passages) > 20000:
        raise HTTPException(422, "Document too large to index")

    records = []

    for i, (locator, text) in enumerate(passages):
        flags = security_flags(text)

        records.append((
            f"{doc_id}-P{i+1}",
            doc_id,
            locator,
            text,
            "quarantined" if flags else "unverified_source",
            json.dumps(flags)
        ))

    (STORE / (sha + suffix)).write_bytes(raw)

    with db() as c:
        c.execute("""
            INSERT OR IGNORE INTO evidence_documents
            VALUES(?,?,?,?,?,?)
        """, (
            doc_id, body.symbol, filename,
            body.source, sha, now()
        ))

        c.executemany("""
            INSERT OR IGNORE INTO evidence_passages
            VALUES(?,?,?,?,?,?)
        """, records)

    return {
        "document_id": doc_id,
        "sha256": sha,
        "passages": len(records),
        "quarantined": sum(
            r[4] == "quarantined" for r in records
        ),
        "source_verified": False,
        "message": (
            "Document indexed. Source authenticity remains unverified."
        )
    }


@router.get("/documents/{symbol}")
def documents(symbol: str):
    validate_symbol(symbol)

    with db() as c:
        return [
            dict(r) for r in c.execute("""
                SELECT d.*,
                COUNT(p.id) AS passages,
                SUM(CASE WHEN p.status='quarantined'
                    THEN 1 ELSE 0 END) AS quarantined
                FROM evidence_documents d
                LEFT JOIN evidence_passages p
                    ON p.document_id=d.id
                WHERE d.symbol=?
                GROUP BY d.id
                ORDER BY d.created_at DESC
            """, (symbol,))
        ]


def retrieve(symbol, query="", limit=8):
    validate_symbol(symbol)

    with db() as c:
        rows = [
            dict(r) for r in c.execute("""
                SELECT p.*, d.filename, d.source, d.sha256
                FROM evidence_passages p
                JOIN evidence_documents d
                    ON d.id=p.document_id
                WHERE d.symbol=?
                AND p.status='unverified_source'
            """, (symbol,))
        ]

    if not rows:
        return []

    tokenize = lambda s: re.findall(r"\w+", s.lower())

    terms = tokenize(
        query or "revenue profit risk debt growth results"
    )

    corpus = [tokenize(r["text"]) for r in rows]

    if not terms or not any(corpus):
        return []

    scores = BM25Okapi(corpus).get_scores(terms)

    candidates = [
        i for i in range(len(rows))
        if set(terms).intersection(corpus[i])
    ]

    order = sorted(
        candidates,
        key=lambda i: scores[i],
        reverse=True
    )[:limit]

    return [
        dict(rows[i], relevance=float(scores[i]))
        for i in order
    ]


class Search(BaseModel):
    symbol: str
    query: str = Field(min_length=1, max_length=500)


@router.post("/search")
def search(body: Search):
    return {
        "results": retrieve(body.symbol, body.query),
        "source_authenticity_verified": False
    }


class Citation(BaseModel):
    passage_id: str
    quotation: str = Field(min_length=12, max_length=1500)


@router.post("/verify")
def verify(body: Citation):
    with db() as c:
        row = c.execute("""
            SELECT p.*, d.source, d.sha256
            FROM evidence_passages p
            JOIN evidence_documents d
                ON d.id=p.document_id
            WHERE p.id=?
        """, (body.passage_id,)).fetchone()

    if row is None:
        return {
            "valid": False,
            "reason": "Unknown passage identifier"
        }

    if row["status"] == "quarantined":
        return {
            "valid": False,
            "reason": "Passage quarantined"
        }

    matched = normalize(body.quotation) in normalize(row["text"])

    return {
        "valid": matched,
        "quotation_matched": matched,
        "source": row["source"],
        "locator": row["locator"],
        "sha256": row["sha256"],
        "source_authenticity_verified": False,
        "semantic_entailment_verified": False
    }


@router.get("/explain/{symbol}/{language}")
def explain(symbol: str, language: str):
    research = company(symbol)
    probability = research["forecast"]["probability_outperform"]*100
    p = f"{probability:.1f}"

    messages = {
        "en": (
            f"The statistical model estimates a {p}% probability "
            "of outperforming the Nifty 50 over 20 trading sessions. "
            "This estimate uses historical prices. It is uncertain "
            "and does not guarantee future returns. "
            "For research and education only."
        ),
        "bn": (
            f"পরিসংখ্যানভিত্তিক মডেল অনুযায়ী আগামী ২০টি "
            f"ট্রেডিং সেশনে নিফটি ৫০-এর তুলনায় ভালো ফলের "
            f"আনুমানিক সম্ভাবনা {p} শতাংশ। "
            "এই অনুমান অতীতের মূল্যতথ্যের উপর নির্ভরশীল। "
            "ভবিষ্যতের লাভ নিশ্চিত নয়। "
            "শুধুমাত্র গবেষণা ও শিক্ষার জন্য।"
        ),
        "hi": (
            f"सांख्यिकीय मॉडल के अनुसार अगले 20 कारोबारी "
            f"सत्रों में निफ्टी 50 से बेहतर प्रदर्शन की "
            f"अनुमानित संभावना {p} प्रतिशत है। "
            "यह अनुमान ऐतिहासिक कीमतों पर आधारित है। "
            "भविष्य के लाभ की कोई गारंटी नहीं है। "
            "केवल शोध और शिक्षा के लिए।"
        )
    }

    if language not in messages:
        raise HTTPException(400, "Unsupported language")

    return {
        "symbol": symbol,
        "language": language,
        "text": messages[language]
    }
