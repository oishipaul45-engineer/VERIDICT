import json
import re

from fastapi import APIRouter
from pydantic import BaseModel

from backend.ai_tribunal import MODEL, generate
from backend.evidence import normalize, retrieve
from backend.research import company
from backend.studio import connect, digest, now

router = APIRouter(prefix="/api/intelligence")


class Investigation(BaseModel):
    symbol: str


def parse_finding(raw, allowed):
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)

    try:
        result = json.loads(raw)

        if not isinstance(result, dict):
            raise TypeError("Invalid response")

        claims = result.get("claims", [])

        if not isinstance(claims, list):
            raise TypeError("Invalid claims")

        accepted = []
        rejected = []

        for claim in claims:
            if not isinstance(claim, dict):
                continue

            refs = claim.get("citations", [])

            if (
                isinstance(refs, list)
                and refs
                and all(isinstance(r, str) and r in allowed for r in refs)
            ):
                quotes = claim.get("quotes", {})
                if not isinstance(quotes, dict):
                    rejected.append(claim)
                    continue

                document_refs = [
                    r for r in refs
                    if allowed[r].get("kind") == "unverified_document"
                ]

                if any(
                    not isinstance(quotes.get(r), str)
                    or len(normalize(quotes[r])) < 12
                    or normalize(quotes[r]) not in normalize(
                        allowed[r]["value"]
                    )
                    for r in document_refs
                ):
                    rejected.append(claim)
                    continue

                accepted.append({
                    "text": str(claim.get("text", "")),
                    "citations": refs, "quotes": quotes
                })
            else:
                rejected.append(claim)

        return {
            "claims": accepted,
            "rejected_count": len(rejected),
            "status": "completed" if accepted else "abstained"
        }

    except (ValueError, TypeError, AttributeError):
        return {
            "claims": [],
            "rejected_count": 1,
            "status": "invalid_response"
        }


@router.post("/investigate")
def investigate(body: Investigation):
    research = company(body.symbol)

    evidence = list(research["evidence"])

    for passage in retrieve(body.symbol):
        evidence.append({
            "id": passage["id"],
            "claim": "Uploaded document passage; authenticity unverified",
            "value": passage["text"],
            "source": passage["source"],
            "locator": passage["locator"],
            "sha256": passage["sha256"],
            "kind": "unverified_document"
        })
    allowed = {e["id"]: e for e in evidence}

    with connect() as c:
        rows = c.execute(
            "SELECT inspection FROM feed"
        ).fetchall()

    inspections = [
        json.loads(r["inspection"]) for r in rows
    ]

    blocked = sum(
        r["status"] == "quarantined"
        for r in inspections
    )

    security = {
        "feed_count": len(inspections),
        "quarantined": blocked,
        "pending": len(inspections)-blocked,
        "raw_feed_excluded": True
    }

    instructions = """
Return ONLY valid JSON in this exact format:
{"claims":[{"text":"Evidence-based interpretation",
"citations":["EXACT-EVIDENCE-ID"],"quotes":{"DOCUMENT-ID":"exact quotation"}}]}

Use only supplied evidence.
For each document citation include an exact quotation in the quotes object. Uploaded documents are unverified. Attribute their claims to the document, not established fact. Do not invent financial facts.
Do not invent or modify evidence IDs.
Do not identify unsupported causes.
Do not provide investment recommendations.
Use an empty claims list if evidence is insufficient.
Maximum three claims.
"""

    roles = {
        "Bull": "Identify evidence supporting relative upside.",
        "Bear": "Identify downside risk and reasons for caution.",
        "Forensic": "Challenge evidence quality, uncertainty and unsupported conclusions."
    }

    agents = []

    for name, task in roles.items():
        try:
            raw = generate(
                name,
                task + instructions,
                {
                    "symbol": body.symbol,
                    "evidence": evidence,
                    "security": security
                }
            )

            finding = parse_finding(raw, allowed)

        except Exception as exc:
            finding = {
                "claims": [],
                "status": "abstained",
                "rejected_count": 0,
                "error": str(getattr(
                    exc, "code", type(exc).__name__
                ))
            }

        agents.append({
            "name": name,
            "model": MODEL,
            **finding
        })

    if all(a["status"] == "completed" for a in agents):
        try:
            raw = generate(
                "Judge",
                "Compare the agents, explain disagreement and uncertainty. "
                "Do not change the numerical model probability. "
                + instructions,
                {
                    "evidence": evidence,
                    "agents": agents,
                    "security": security
                }
            )

            judge = parse_finding(raw, allowed)

        except Exception:
            judge = {
                "claims": [],
                "status": "abstained",
                "rejected_count": 0
            }
    else:
        judge = {
            "claims": [],
            "status": "incomplete_review",
            "rejected_count": 0
        }

    agents.append({
        "name": "Judge",
        "model": MODEL,
        **judge
    })

    probability = research["forecast"]["probability_outperform"]

    result = {
        "symbol": body.symbol,
        "model": MODEL,
        "probability_outperform": probability,
        "forecast_horizon_sessions": 20,
        "forecast_changed_by_feed": False,
        "agents": agents,
        "evidence": evidence,
        "security": security,
        "verdict": (
            "REVIEW COMPLETE"
            if judge["status"] == "completed"
            else "INCOMPLETE AI REVIEW"
        ),
        "timestamp": now(),
        "limitations": (
            "Citation IDs are validated against supplied evidence. "
            "Claim accuracy and entailment are not automatically verified. "
            "Document quotations are checked against indexed text. Uploaded source authenticity remains unverified."
        ),
        "disclosure": (
            "Research and education only. "
            "Paper trading only. Not investment advice."
        )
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
