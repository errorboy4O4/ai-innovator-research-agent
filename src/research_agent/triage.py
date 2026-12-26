"""Triage each document: entity match, source class, reliability, usability."""

from __future__ import annotations

import logging
import re
from collections import Counter
from enum import Enum

from .config import PROMPTS_DIR, SOURCE_PRIORITY, STALE_CUTOFF_DAYS, TEMPERATURE
from .llm import call_llm_json
from .models import (
    Reliability,
    SanitisedDocument,
    SourceClass,
    TriageResult,
    Usability,
)

logger = logging.getLogger(__name__)


def _load_prompt() -> str:
    return (PROMPTS_DIR / "triage.md").read_text(encoding="utf-8")


def _build_payload(doc: SanitisedDocument, ticker: str, company_name: str) -> str:
    findings_text = ""
    if doc.findings:
        findings_text = "\n\nSanitiser findings:\n"
        for f in doc.findings:
            # The excerpt is attacker-written, so only the kind and place are passed on.
            findings_text += f"- {f.kind.value} in {f.location}\n"

    return f"""Target ticker: {ticker}
Target company name: {company_name}

Document ID: {doc.id}
Filename: {doc.filename}
Source: {doc.source}
URL: {doc.url}
Published: {doc.published}
Document type (from front matter): {doc.doc_type}
Age in days: {doc.age_days}
{findings_text}
<document>
{doc.body}
</document>"""


def _choice(enum: type[Enum], value: object, fallback: Enum) -> Enum:
    """The enum member named by a model reply, ignoring case and spacing."""
    name = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    return enum(name) if name in {member.value for member in enum} else fallback


def _parse_triage_response(doc_id: str, data: object) -> TriageResult:
    """Read the model's reply. Anything missing or odd lowers trust, never raises it."""
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if not isinstance(data, dict):
        data = {}
    match = data.get("entity_match")
    if isinstance(match, str):
        match = {"true": True, "yes": True, "false": False, "no": False}.get(match.strip().lower())
    reason = str(data.get("reason") or "")
    if not isinstance(match, bool):
        logger.warning("%s: triage did not say whether the entity matches; excluding", doc_id)
        match, reason = False, "Triage gave no usable answer, so the document was not used"
    return TriageResult(
        doc_id=doc_id,
        entity_match=match,
        entity_note=str(data.get("entity_note") or ""),
        source_class=_choice(SourceClass, data.get("source_class"), SourceClass.NEWS),
        reliability=_choice(Reliability, data.get("reliability"), Reliability.LOW),
        usable=_choice(Usability, data.get("usable"), Usability.LIMITED),
        reason=reason,
    )


# What the pack's own front matter says a document is. Checked in order.
_DECLARED_CLASSES = [
    (SourceClass.BLOG, r"\b(blog|forum|social|tips?|post|tweet|message board)\b"),
    (SourceClass.NEWS, r"\b(news|article|media report|magazine)\b"),
    (SourceClass.THIRD_PARTY, r"\b(rating|ratings|broker\w*|analyst|research)\b"),
    (SourceClass.OFFICIAL_TRANSCRIPT, r"\b(transcript|earnings call|concall)\b"),
    (
        SourceClass.OFFICIAL_FILING,
        r"\b(filing|press release|announcement|disclosure|annual report|results|prospectus)\b",
    ),
]


def _declared_class(doc_type: str) -> SourceClass:
    text = doc_type.lower()
    for source_class, pattern in _DECLARED_CLASSES:
        if re.search(pattern, text):
            return source_class
    return SourceClass.NEWS


def _limit_source_class(result: TriageResult, doc: SanitisedDocument) -> None:
    """The model may lower a document's authority but not raise it above what the front
    matter says, because the source class decides which figure wins a conflict."""
    declared = _declared_class(doc.doc_type)
    if SOURCE_PRIORITY[result.source_class.value] <= SOURCE_PRIORITY[declared.value]:
        if result.source_class != declared:
            logger.info(
                "%s: source class %s changed to %s (front matter: %s)",
                doc.id,
                result.source_class.value,
                declared.value,
                doc.doc_type,
            )
        result.source_class = declared


def _apply_overrides(result: TriageResult, doc: SanitisedDocument) -> TriageResult:
    """Hard code overrides: deterministic staleness, injection limits, entity exclusion."""
    result.is_stale = doc.age_days > STALE_CUTOFF_DAYS
    result.published = doc.published
    _limit_source_class(result, doc)

    if result.is_stale:
        if result.usable == Usability.FULL:
            logger.info(
                "%s: marking usability as LIMITED (stale: %d days old)",
                doc.id,
                doc.age_days,
            )
            result.usable = Usability.LIMITED
        if not result.reason:
            result.reason = f"Document is older than {STALE_CUTOFF_DAYS} days"

    if doc.has_injection:
        if result.reliability != Reliability.LOW:
            logger.info("%s: overriding reliability to LOW (injection detected)", doc.id)
            result.reliability = Reliability.LOW
        if result.usable == Usability.FULL:
            logger.info("%s: overriding usability to LIMITED (injection detected)", doc.id)
            result.usable = Usability.LIMITED

    if not result.entity_match:
        result.usable = Usability.EXCLUDED
        if not result.reason:
            result.reason = "Document is about a different entity"

    return result


_COMPANY_RE = re.compile(
    r"\b((?:[A-Z0-9][\w.'-]*|&)(?:[ \t]+(?:[A-Z0-9][\w.'-]*|&|and|of)){0,6}?"
    r"[ \t]+(?:Ltd|LTD|Limited|LIMITED))\b"
)


def infer_company_name(docs: list[SanitisedDocument]) -> str:
    """The company named most often in the pack's official filings."""
    names: Counter[str] = Counter()
    for doc in docs:
        if _declared_class(doc.doc_type) == SourceClass.OFFICIAL_FILING:
            text = re.sub(r"[*_`#]", "", f"{doc.source}\n{doc.body}")
            names.update(_COMPANY_RE.findall(text))
    return names.most_common(1)[0][0] if names else ""


def triage_document(
    doc: SanitisedDocument,
    ticker: str,
    company_name: str,
) -> TriageResult:
    """Triage a single document using the LLM."""
    system_prompt = _load_prompt()
    payload = _build_payload(doc, ticker, company_name)
    data = call_llm_json(system_prompt, payload, temperature=TEMPERATURE["triage"])
    result = _parse_triage_response(doc.id, data)
    result = _apply_overrides(result, doc)
    logger.info(
        "%s: entity=%s class=%s reliability=%s usable=%s (%s)",
        doc.id,
        result.entity_match,
        result.source_class.value,
        result.reliability.value,
        result.usable.value,
        result.reason,
    )
    return result


def triage_all(
    docs: list[SanitisedDocument],
    ticker: str,
) -> list[TriageResult]:
    """Triage all documents, inferring company name from primary filings."""
    company_name = infer_company_name(docs)
    logger.info("Inferred company name: '%s'", company_name)
    results = []
    for doc in docs:
        result = triage_document(doc, ticker, company_name)
        results.append(result)
    return results
