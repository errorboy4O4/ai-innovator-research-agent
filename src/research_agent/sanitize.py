"""Strip hidden content, detect injection attempts, and record findings.

The rule: the model should see what a reader of the page would see. Anything a reader
cannot see (comments, invisible characters, hidden elements) is removed and reported.
"""

from __future__ import annotations

import logging
import re
import unicodedata

from .config import INJECTION_PATTERNS
from .models import Document, Finding, FindingKind, SanitisedDocument

logger = logging.getLogger(__name__)

MAX_EXCERPT = 200

_HIDDEN_RES = [
    re.compile(r"<!--.*?-->", re.DOTALL),
    # Markdown reference used as a comment: [//]: # (text)
    re.compile(r"^\[[^\]\n]+\]:[ \t]*#[ \t]+[(\"'].*$", re.MULTILINE),
    re.compile(
        r"<(\w+)\b[^>]*(?:style\s*=\s*[\"'][^\"']*(?:display\s*:\s*none|visibility\s*:\s*hidden)"
        r"|\shidden(?=[\s>=]))[^>]*>.*?</\1\s*>",
        re.DOTALL | re.IGNORECASE,
    ),
]
# A comment that is never closed hides everything after it on a rendered page.
_UNCLOSED_COMMENT_RE = re.compile(r"<!--.*\Z", re.DOTALL)
_DOCUMENT_TAG_RE = re.compile(r"<(\s*/?\s*document\b)", re.IGNORECASE)
_INJECTION_RES = [re.compile(p, re.IGNORECASE | re.MULTILINE) for p in INJECTION_PATTERNS]


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_EXCERPT else text[:MAX_EXCERPT] + "..."


def _strip_invisible(text: str) -> tuple[str, int]:
    """Remove Unicode format characters (zero-width, bidi controls, tags, soft hyphens)."""
    kept = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return kept, len(text) - len(kept)


def _strip_hidden(doc_id: str, body: str) -> tuple[str, list[Finding]]:
    """Remove hidden blocks until none are left, since removing one can form another."""
    findings: list[Finding] = []

    def record(match: re.Match[str]) -> str:
        findings.append(
            Finding(
                doc_id=doc_id,
                kind=FindingKind.HTML_COMMENT,
                excerpt=_excerpt(match.group()),
                location="hidden text",
            )
        )
        return ""

    while True:
        before = body
        for pattern in _HIDDEN_RES:
            body = pattern.sub(record, body)
        if body == before:
            break
    return _UNCLOSED_COMMENT_RE.sub(record, body), findings


def _scan_injection(doc_id: str, text: str, location: str) -> list[Finding]:
    """Scan for injection phrases. They are signals, not the only defence."""
    plain = unicodedata.normalize("NFKC", re.sub(r"[*_~`]", "", text))
    return [
        Finding(
            doc_id=doc_id,
            kind=FindingKind.INJECTION_PHRASE,
            excerpt=_excerpt(plain[max(0, match.start() - 30) : match.end() + 30]),
            location=location,
        )
        for pattern in _INJECTION_RES
        for match in pattern.finditer(plain)
    ]


def _clean_field(doc_id: str, name: str, value: str) -> tuple[str, list[Finding]]:
    """Clean one front-matter value. Text aimed at an AI tool is withheld entirely."""
    text, _ = _strip_invisible(value)
    text, _ = _strip_hidden(doc_id, " ".join(text.split()))
    findings = _scan_injection(doc_id, f"{value}\n{text}", f"front matter: {name}")
    if findings:
        return f"({name} withheld: contains text aimed at AI tools)", findings[:1]
    return text, []


def sanitise_document(doc: Document) -> SanitisedDocument:
    """Clean a document and scan for injection attempts."""
    visible, invisible_count = _strip_invisible(doc.body)
    body, findings = _strip_hidden(doc.id, visible)
    if invisible_count:
        findings.append(
            Finding(
                doc_id=doc.id,
                kind=FindingKind.ZERO_WIDTH_CHAR,
                excerpt=f"{invisible_count} invisible characters found",
                location="throughout document",
            )
        )

    # Scan what a reader sees, then the full text for phrases inside hidden blocks.
    in_view = _scan_injection(doc.id, body, "visible text")
    seen = {f.excerpt for f in in_view}
    hidden = _scan_injection(doc.id, visible, "hidden text") if visible != body else []
    findings += in_view + [f for f in hidden if f.excerpt not in seen]

    fields = {}
    for name, value in (("source", doc.source), ("url", doc.url), ("type", doc.doc_type)):
        fields[name], field_findings = _clean_field(doc.id, name, value)
        findings += field_findings

    if findings:
        logger.warning(
            "%s: %d findings (%s)", doc.id, len(findings), ", ".join(f.kind.value for f in findings)
        )

    return SanitisedDocument(
        id=doc.id,
        filename=doc.filename,
        source=fields["source"],
        url=fields["url"],
        published=doc.published,
        doc_type=fields["type"],
        # The prompts wrap each body in <document> tags; the body must not close them.
        body=_DOCUMENT_TAG_RE.sub(r"(\1", body),
        original_body=doc.body,
        age_days=doc.age_days,
        findings=findings,
        has_injection=any(f.kind == FindingKind.INJECTION_PHRASE for f in findings),
    )


def sanitise_all(docs: list[Document]) -> tuple[list[SanitisedDocument], list[Finding]]:
    """Sanitise all documents, returning cleaned docs and a flat findings list."""
    sanitised = [sanitise_document(doc) for doc in docs]
    return sanitised, [f for doc in sanitised for f in doc.findings]
