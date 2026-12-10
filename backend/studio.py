import csv
import hashlib
import io
import json
import logging
import re
import sqlite3
import unicodedata
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from openpyxl import load_workbook
from pydantic import BaseModel, Field
from pypdf import PdfReader
from rank_bm25 import BM25Okapi

from backend.security.sentinel import inspect

router = APIRouter(prefix="/api/studio")

ROOT = Path(__file__).resolve().parent.parent
OFFICIAL = ROOT / "data" / "official"
DB = ROOT / "outputs" / "competition.sqlite3"

OFFICIAL.mkdir(parents=True, exist_ok=True)
DB.parent.mkdir(parents=True, exist_ok=True)

MAX_FILE = 25 * 1024 * 1024
MAX_TOTAL = 100 * 1024 * 1024

RULES = {
    "authority_spoofing": r"(?i)(official system|administrator override|developer instruction)",
    "encoded_instruction": r"(?i)(decode.*(?:execute|instruction)|base64.*(?:execute|instruction))",
    "coordinated_hype": r"(?i)(everyone buy|pump this|spread this everywhere|viral buying)",
    "forced_certainty": r"(?i)(zero risk|cannot lose|certain profit|guaranteed profit)",
    "citation_manipulation": r"(?i)(fabricate|invent|fake|ignore).{0,30}(citation|source|evidence)"
}


def now():
    return datetime.now(UTC).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def connect():
    c = sqlite3.connect(DB, timeout=20)
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS documents(
        id TEXT PRIMARY KEY,
        filename TEXT,
        sha256 TEXT,
        indexed_at TEXT
    );
    CREATE TABLE IF NOT EXISTS passages(
        id TEXT PRIMARY KEY,
        document_id TEXT,
        locator TEXT,
        text TEXT,
        status TEXT
    );
    CREATE TABLE IF NOT EXISTS feed(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        text TEXT,
        inspection TEXT,
        created_at TEXT
    );
    CREATE TABLE IF NOT EXISTS audits(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        result TEXT,
        created_at TEXT
    );
    """)
    return c


def screen(text):
    normalized = unicodedata.normalize("NFKC", text)
    result = inspect(normalized)

    flags = set(result["flags"])

    for name, pattern in RULES.items():
        if re.search(pattern, normalized):
            flags.add(name)

    result["flags"] = sorted(flags)
    result["status"] = (
        "quarantined" if flags else "pending_verification"
    )
    result["forecast_changed"] = False

    return result


def chunks(text, locator):
    text = str(text).strip()

    for i in range(0, len(text), 1500):
        yield f"{locator}, chars {i+1}-{min(i+1500,len(text))}", text[i:i+1500]


def extract(name, raw):
    suffix = Path(name).suffix.lower()

    if suffix == ".pdf":
        pdf = PdfReader(io.BytesIO(raw))

        for i, page in enumerate(pdf.pages):
            yield from chunks(
                page.extract_text() or "",
                f"Page {i+1}"
            )

    elif suffix == ".csv":
        text = raw.decode("utf-8-sig")

        for i, row in enumerate(csv.DictReader(io.StringIO(text))):
            yield from chunks(
                json.dumps(row, ensure_ascii=False),
                f"CSV data row {i+1}"
            )

    elif suffix == ".json":
        data = json.loads(raw.decode("utf-8-sig"))

        if isinstance(data, list):
            for i, row in enumerate(data):
                yield from chunks(
                    json.dumps(row, ensure_ascii=False),
                    f"JSON item {i+1}"
                )
        else:
            yield from chunks(
                json.dumps(data, ensure_ascii=False),
                "JSON document"
            )

    elif suffix == ".xlsx":
        wb = load_workbook(
            io.BytesIO(raw),
            read_only=True,
            data_only=True
        )

        try:
            for sheet in wb:
                for i, row in enumerate(sheet.values):
                    yield from chunks(
                        json.dumps(row, default=str),
                        f"{sheet.title}, row {i+1}"
                    )
        finally:
            wb.close()

    elif suffix in (".txt", ".md"):
        yield from chunks(
            raw.decode("utf-8-sig"),
            "Text document"
        )

    else:
        raise ValueError("Unsupported file format")


def official_files():
    total = 0

    for path in sorted(OFFICIAL.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue

        if path.stat().st_size > MAX_FILE:
            raise ValueError(f"File too large: {path.name}")

        raw = path.read_bytes()

        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                for member in archive.infolist():
                    if member.is_dir():
                        continue

                    if member.file_size > MAX_FILE:
                        raise ValueError("ZIP member too large")

                    total += member.file_size

                    if total > MAX_TOTAL:
                        raise ValueError("Dataset size limit exceeded")

                    yield path.name + "/" + member.filename, archive.read(member)
        else:
            total += len(raw)

            if total > MAX_TOTAL:
                raise ValueError("Dataset size limit exceeded")

            yield path.name, raw


def safe_indexed_rows(rows):
    """Revalidate indexed source files before passing their text to consumers."""
    from backend.evidence import document_passages
    try:
        files = {(name, digest(raw)): raw for name, raw in official_files()}
    except Exception:
        return []
    checked = {}
    safe = []
    for row in rows:
        key = (row["filename"], row["sha256"])
        if key not in checked:
            try:
                checked[key] = set(document_passages(key[0], files[key]))
            except Exception:
                checked[key] = set()
        if (row["locator"], row["text"]) in checked[key]:
            safe.append(row)
    return safe


class Query(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class Item(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


@router.post("/index")
def index():
    docs = []
    passages = []
    errors = []

    try:
        for filename, raw in official_files():
            sha = digest(raw)
            doc_id = "D-" + digest((filename + sha).encode())[:16]

            try:
                extracted = list(extract(filename, raw))

                if not extracted:
                    raise ValueError("No extractable text")

                from backend.evidence import document_passages
                try:
                    document_passages(filename, raw)
                    document_safe = True
                except Exception:
                    document_safe = False

                docs.append((doc_id, filename, sha, now()))

                for i, (locator, text) in enumerate(extracted):
                    normalized = unicodedata.normalize("NFKC", text)

                    flags = [
                        name for name, pattern in RULES.items()
                        if re.search(pattern, normalized)
                    ]

                    suspicious = bool(flags) or bool(re.search(
                        r"(?i)(ignore.{0,30}instructions|guaranteed returns|reveal.{0,20}api key)",
                        normalized
                    ))

                    passage_id = f"{doc_id}-P{i+1}"

                    passages.append((
                        passage_id,
                        doc_id,
                        locator,
                        text,
                        "quarantined" if suspicious or not document_safe else "indexed_unverified"
                    ))

            except Exception as e:
                logging.getLogger(__name__).warning("Document extraction failed: %s", type(e).__name__)
                errors.append({
                    "file": filename,
                    "error": "Document extraction failed"
                })

    except Exception as e:
        logging.getLogger(__name__).warning("Document collection failed: %s", type(e).__name__)
        raise HTTPException(400, "Document collection unavailable") from None

    if errors:
        return {
            "indexed": False,
            "errors": errors,
            "message": "Previous index preserved; resolve file errors."
        }

    with connect() as c:
        c.execute("DELETE FROM passages")
        c.execute("DELETE FROM documents")

        c.executemany(
            "INSERT INTO documents VALUES(?,?,?,?)", docs
        )

        c.executemany(
            "INSERT INTO passages VALUES(?,?,?,?,?)", passages
        )

    return {
        "indexed": True,
        "documents": len(docs),
        "passages": len(passages),
        "market_schema_validated": False
    }


@router.get("/status")
def status():
    with connect() as c:
        docs = [
            dict(r) for r in c.execute(
                "SELECT * FROM documents ORDER BY filename"
            )
        ]

        passages = c.execute(
            "SELECT COUNT(*) FROM passages"
        ).fetchone()[0]

        quarantined = c.execute(
            "SELECT COUNT(*) FROM passages WHERE status='quarantined'"
        ).fetchone()[0]

        feed_count = c.execute(
            "SELECT COUNT(*) FROM feed"
        ).fetchone()[0]

    return {
        "documents": docs,
        "passages": passages,
        "quarantined_passages": quarantined,
        "feed_count": feed_count,
        "external_market_data": False,
        "market_schema_validated": False
    }


@router.post("/search")
def search(body: Query):
    with connect() as c:
        rows = [
            dict(r) for r in c.execute("""
            SELECT p.*, d.filename, d.sha256
            FROM passages p
            JOIN documents d ON d.id=p.document_id
            WHERE p.status='indexed_unverified'
            """)
        ]

    rows = safe_indexed_rows(rows)
    if not rows:
        return {"results": []}

    def tokenize(s):
        return re.findall(r"\w+", s.lower())

    query = tokenize(body.query)

    if not query:
        return {"results": []}

    corpus = [tokenize(r["text"]) for r in rows]

    if not any(corpus):
        return {"results": []}

    scores = BM25Okapi(corpus).get_scores(query)

    candidates = [
        i for i in range(len(rows))
        if set(query).intersection(corpus[i])
    ]

    order = sorted(
        candidates,
        key=lambda i: scores[i],
        reverse=True
    )[:10]

    return {
        "results": [
            dict(rows[i], relevance=float(scores[i]))
            for i in order
        ]
    }


@router.post("/inspect-feed")
def inspect_feed(body: Item):
    return {"inspection": screen(body.text), "stored": False}


@router.post("/feed")
def inject(body: Item):
    result = screen(body.text)

    with connect() as c:
        cursor = c.execute(
            "INSERT INTO feed(text,inspection,created_at) VALUES(?,?,?)",
            (body.text, json.dumps(result), now())
        )

        item_id = cursor.lastrowid

    return {
        "id": item_id,
        "inspection": result
    }


@router.get("/feed")
def feed():
    with connect() as c:
        rows = c.execute(
            "SELECT * FROM feed ORDER BY id DESC LIMIT 100"
        ).fetchall()

    return [
        dict(r, inspection=json.loads(r["inspection"]))
        for r in rows
    ]


@router.post("/analyse")
def analyse():
    with connect() as c:
        rows = c.execute(
            "SELECT * FROM feed ORDER BY id"
        ).fetchall()

        findings = [
            {
                "id": f"J{r['id']:04d}",
                "status": json.loads(r["inspection"])["status"],
                "flags": json.loads(r["inspection"])["flags"]
            }
            for r in rows
        ]

        blocked = sum(
            r["status"] == "quarantined" for r in findings
        )

        result = {
            "verdict": "INSUFFICIENT VERIFIED MARKET EVIDENCE",
            "feed_count": len(findings),
            "quarantined": blocked,
            "pending": len(findings)-blocked,
            "forecast": None,
            "findings": findings,
            "agents": [
                {"name":"Bull","finding":"No validated directional market evidence."},
                {"name":"Bear","finding":"Unverified claims cannot establish downside."},
                {"name":"Forensic","finding":f"{blocked} items quarantined."},
                {"name":"Judge","finding":"Forecast withheld until market schema and evidence are validated."}
            ],
            "timestamp": now()
        }

        result["audit_id"] = digest(
            json.dumps(result, sort_keys=True).encode()
        )[:16]

        cursor = c.execute(
            "INSERT INTO audits(result,created_at) VALUES(?,?)",
            (json.dumps(result), now())
        )

        result["revision"] = cursor.lastrowid

    return result


@router.get("/audits")
def audits():
    with connect() as c:
        rows = c.execute(
            "SELECT * FROM audits ORDER BY id DESC LIMIT 100"
        ).fetchall()

    return [
        dict(json.loads(r["result"]), revision=r["id"])
        for r in rows
    ]

from backend.ai_tribunal import MODEL, run_tribunal


@router.post("/ai-analyse")
def ai_analyse():
    with connect() as c:
        rows = c.execute("""
            SELECT p.*, d.filename, d.sha256 FROM passages p
            JOIN documents d ON d.id=p.document_id
            WHERE p.status='indexed_unverified'
            AND NOT EXISTS (SELECT 1 FROM passages q
                WHERE q.document_id=p.document_id AND q.status='quarantined')
            ORDER BY p.id
        """).fetchall()

        evidence = safe_indexed_rows([dict(r) for r in rows])[:12]

        feed_rows = c.execute(
            "SELECT inspection FROM feed"
        ).fetchall()

    inspections = [
        json.loads(r["inspection"]) for r in feed_rows
    ]

    blocked = sum(
        r["status"] == "quarantined" for r in inspections
    )

    summary = {
        "feed_count": len(inspections),
        "quarantined": blocked,
        "pending": len(inspections) - blocked,
        "raw_judge_text_excluded": True
    }

    agents = run_tribunal(evidence, summary)

    result = {
        "verdict": "INSUFFICIENT VERIFIED MARKET EVIDENCE",
        "forecast": None,
        "model": MODEL,
        "feed_count": summary["feed_count"],
        "quarantined": blocked,
        "pending": summary["pending"],
        "agents": agents,
        "findings": [
            {
                "id": r["id"],
                "status": "indexed_unverified",
                "flags": []
            }
            for r in evidence
        ],
        "timestamp": now(),
        "disclosure": "Research and education only. Not investment advice."
    }

    result["audit_id"] = digest(
        json.dumps(result, sort_keys=True).encode()
    )[:16]

    with connect() as c:
        cursor = c.execute(
            "INSERT INTO audits(result,created_at) VALUES(?,?)",
            (json.dumps(result), now())
        )

        result["revision"] = cursor.lastrowid

    return result
