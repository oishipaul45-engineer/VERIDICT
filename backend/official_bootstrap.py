"""Curated NSE-hosted filings for fresh ephemeral deployments.

Symbol attribution and publication dates remain unverified by the ingestion pipeline.
"""
import json
import logging

from backend.official_v16 import ImportRequest, db, import_document, screen_passage

MANIFEST = (
    ("HDFCBANK.NS", "https://nsearchives.nseindia.com/corporate/HDFCBANK_17012026143925_SEResultReg3017012026.pdf"),
    ("RELIANCE.NS", "https://nsearchives.nseindia.com/corporate/kavinavora_24042026192751_SE_24042026_FR.pdf"),
    ("TCS.NS", "https://nsearchives.nseindia.com/corporate/TCS_CORPCS_09042026155806_PressReleaseletter_signed.pdf"),
)


def retry_transient_screening(document):
    """Retry only transient screening failures, after original-page revalidation."""
    from backend.evidence_v162 import verify_passage
    from backend.security_v20 import document_check

    sha = document["sha256"]
    if not document_check(sha).get("usable"):
        return
    with db() as conn:
        rows = [dict(row) for row in conn.execute(
            "SELECT p.*, d.sha256 FROM passages p JOIN documents d ON d.id=p.document_id "
            "WHERE p.document_id=? AND p.status='quarantined'", (document["id"],))]
    updates = []
    for row in rows:
        try:
            flags = json.loads(row["flags"])
        except (TypeError, ValueError):
            continue
        if flags not in (["semantic_analysis_unavailable"], ["security_check_failed"]):
            continue
        checked = verify_passage(row)
        if not checked["document_hash_verified"] or not checked["original_page_verified"]:
            continue
        status, new_flags = screen_passage(row["text"])
        updates.append((status, json.dumps(new_flags), row["id"], row["flags"]))
    if updates:
        with db() as conn:
            conn.executemany("UPDATE passages SET status=?, flags=? WHERE id=? AND status='quarantined' AND flags=?", updates)



def refresh_manifest():
    results = []
    for symbol, url in MANIFEST:
        try:
            result = import_document(ImportRequest(symbol=symbol, url=url))
            if result["status"] == "already_indexed":
                retry_transient_screening(result["document"])
            results.append({"symbol": symbol, "status": result["status"]})
        except Exception:
            # Each source is independent; retry failures on the next cycle.
            logging.getLogger(__name__).exception("Official filing unavailable for %s", symbol)
            results.append({"symbol": symbol, "status": "unavailable"})
    return results
