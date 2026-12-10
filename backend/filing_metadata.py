"""Conservative metadata checks on extracted original filing pages.

Matches establish what the document states, not publication authenticity.
"""
import hashlib
import io
import re
from datetime import datetime

from pypdf import PdfReader
from pypdf.errors import PdfReadError

ISSUERS = {
    "HDFCBANK.NS": r"\bhdfc\s+bank\s+limited\b",
    "RELIANCE.NS": r"\breliance\s+industries\s+limited\b",
    "TCS.NS": r"\btata\s+consultancy\s+services\s+limited\b",
}
DATE = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}"


def _date(value):
    try:
        return datetime.strptime(re.sub(r"\s+", " ", value.replace(",", "")).strip(), "%B %d %Y").date().isoformat()
    except ValueError:
        return None


def _identity(symbol, flat):
    named = [key for key, pattern in ISSUERS.items() if re.search(pattern, flat, re.IGNORECASE)]
    ticker_pattern = r"\b(?:trading\s+symbol|symbol|scrip\s+code)\s*[:\-]\s*"
    tickers = [key for key in ISSUERS if re.search(ticker_pattern + re.escape(key.removesuffix(".NS")) + r"\b", flat, re.IGNORECASE)]
    ticker_match = symbol in tickers
    other = [key for key in set(named + tickers) if key != symbol]
    if other:
        return "conflicting" if symbol in named else "mismatch"
    if symbol in named and ticker_match:
        return "matched_in_original_cover_page"
    return "unverified"


def _dates(cover, flat, result):
    dates = {_date(m.group(1)) for m in re.finditer(r"(?im)^\s*(" + DATE + r")\s*$", cover)}
    dates.discard(None)
    if len(dates) == 1:
        result["document_date"] = dates.pop()
        result["document_date_status"] = "stated_on_original_cover_page"
    elif len(dates) > 1:
        result["document_date_status"] = "conflicting"
    periods = {_date(m.group(1)) for m in re.finditer(r"\b(?:quarter|year|months?)\s+(?:and\s+(?:year|\w+[- ]months?)\s+)?ended\s+(" + DATE + r")", flat, re.IGNORECASE)}
    periods.discard(None)
    if len(periods) == 1:
        result["reporting_period_end"] = periods.pop()
        result["reporting_period_status"] = "stated_on_original_cover_page"
    elif len(periods) > 1:
        result["reporting_period_status"] = "conflicting"
    if result["document_date"] and result["reporting_period_end"] and result["reporting_period_end"] > result["document_date"]:
        result["reporting_period_status"] = "conflicting"
        result["reporting_period_end"] = None


def inspect_pages(symbol, pages):
    result = {
        "identity_status": "unverified", "company_identity_verified": False,
        "identity_verification_scope": "document_statement_only",
        "document_date": None, "document_date_status": "unverified",
        "reporting_period_end": None, "reporting_period_status": "unverified",
        "publication_date": None, "publication_date_verified": False,
        "publication_authenticity_verified": False,
    }
    if not pages or symbol not in ISSUERS:
        return result
    cover = pages[0]
    flat = re.sub(r"\s+", " ", cover)
    result["identity_status"] = _identity(symbol, flat)
    result["company_identity_verified"] = result["identity_status"] == "matched_in_original_cover_page"
    _dates(cover, flat, result)
    return result


def inspect_document(path, sha256, symbol):
    """Read metadata only after verifying the original document bytes."""
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha256:
            return None
        reader = PdfReader(io.BytesIO(raw))
        if not reader.pages:
            return None
        return inspect_pages(symbol, [reader.pages[0].extract_text() or ""])
    except (OSError, PdfReadError, ValueError, TypeError, IndexError, EOFError):
        return None
