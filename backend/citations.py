"""Deterministic source-linked findings for generated reports."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CitedFinding:
    statement: str
    reference: str


def supported_finding(number, claim, source, documents=None):
    evidence_ids = claim.get("evidence_ids", [])
    if claim.get("status") != "supported" or not evidence_ids or source is None:
        return None
    if claim.get("citation_sources") and documents is not None:
        references = []
        for link in claim["citation_sources"]:
            document = documents.get(link["document_id"])
            if document is None:
                return None
            location = f"page {link['page']}" if link.get("page") else "abstract only"
            references.append(
                f"{document.title}. {document.url or 'Uploaded document'}. {location}. Evidence: {link['evidence_id']}"
            )
        return CitedFinding(f"{number}. {claim['statement']} [{number}]", f"[{number}] " + " | ".join(references))
    location = f"page {claim['page']}" if claim.get("page") else "abstract only"
    year = f" ({source.year})" if source.year else ""
    return CitedFinding(
        f"{number}. {claim['statement']} [{number}]",
        f"[{number}] {source.title}{year}. {source.url or 'Uploaded document'}. "
        f"{location}. Evidence: {', '.join(evidence_ids)}",
    )


def traceable(db, project_id, claim):
    """Fail closed if any material assertion or document link lost its source."""
    from .db import Chunk, Document
    from .verification import normalize

    body = claim.body
    parts = body.get("rationale_parts", [])
    if (
        claim.project_id != project_id
        or claim.kind != "claim"
        or body.get("status") != "supported"
        or body.get("verification_gate") != "complete"
        or not parts
    ):
        return False
    quotes = body.get("evidence_quotes", {})
    links = body.get("citation_sources", [])
    ids = set(body.get("evidence_ids", []))
    if not ids or ids != set(quotes) or ids != {link.get("evidence_id") for link in links}:
        return False
    for link in links:
        key = link["evidence_id"]
        chunk = db.get(Chunk, key)
        if (
            not chunk
            or chunk.project_id != project_id
            or chunk.document_id != link.get("document_id")
            or chunk.page != link.get("page")
            or not quotes[key]
        ):
            return False
        doc = db.get(Document, chunk.document_id)
        if not doc or doc.project_id != project_id:
            return False
        if any(not normalize(q) or normalize(q) not in normalize(chunk.text) for q in quotes[key]):
            return False
    for part in parts:
        if part.get("status") != "supported" or not part.get("witnesses"):
            return False
        for witness in part["witnesses"]:
            if witness.get("quote") not in quotes.get(witness.get("evidence_id"), []):
                return False
    return True
