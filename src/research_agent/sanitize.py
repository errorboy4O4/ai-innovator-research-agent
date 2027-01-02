"""Strip hidden content, detect injection attempts, and record findings.

The rule: the model should see what a reader of the page would see. Anything a reader
cannot see (comments, invisible characters, hidden elements) is removed and reported.
"""

from __future__ import annotations

import html
import logging
import re
import unicodedata

from .config import INJECTION_PATTERNS
from .models import Document, Finding, FindingKind, SanitisedDocument

logger = logging.getLogger(__name__)

MAX_EXCERPT = 200

# Markdown reference used as a comment: [//]: # (text)
_MARKDOWN_COMMENT_RE = re.compile(r"^\[[^\]\n]+\]:[ \t]*#[ \t]+[(\"'].*$", re.MULTILINE)
_TAG_RE = re.compile(
    r"<(?P<close>/)?(?P<name>[a-zA-Z][\w-]*)(?P<attrs>(?:[^<>\"']|\"[^\"<]*\"|'[^'<]*')*|[^<>]*)>"
)
_HIDDEN_ATTRS_RE = re.compile(
    r"(?:^|\s)hidden(?=[\s=/]|$)|display\s*:\s*none|visibility\s*:\s*hidden"
    r"|(?:font-size|opacity)\s*:\s*0(?![.\d]*[1-9])",
    re.IGNORECASE,
)
_STYLE_COMMENT_RE = re.compile(r"/\*.*?(?:\*/|\Z)", re.DOTALL)
_NEVER_SHOWN = {"script", "style", "template"}
_VOID_TAGS = set("area base br col embed hr img input link meta source track wbr".split())
# A browser ignores the slash in "<div hidden/>", except on these tags inside a drawing.
_DRAWINGS = {"svg", "math"}
_DRAWING_TAGS = _DRAWINGS | set(
    "g path rect circle ellipse line polyline polygon text tspan use image stop".split()
)
MAX_PASSES = 10
# Tags that our own prompts use to mark where data starts and ends.
_WRAPPER_TAG_RE = re.compile(
    r"<(\s*/?\s*(?:document|target_filing_excerpt|source_data|brief|evidence|passages)\b)",
    re.IGNORECASE,
)
_INJECTION_RES = [re.compile(p, re.IGNORECASE | re.MULTILINE) for p in INJECTION_PATTERNS]


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_EXCERPT else text[:MAX_EXCERPT] + "..."


def _strip_invisible(text: str) -> tuple[str, int]:
    """Remove Unicode format characters (zero-width, bidi controls, tags, soft hyphens) and
    the variation selectors that can spell out a hidden message."""
    kept = "".join(
        c for c in text if unicodedata.category(c) != "Cf" and not "\U000e0100" <= c <= "\U000e01ef"
    )
    return kept, len(text) - len(kept)


def one_line(text: str) -> str:
    """Document text made safe to quote inside a prompt: one line, and no tags, so it
    cannot imitate a heading, a table row or the end of a data block."""
    return re.sub(r"<(?=\s*/?\s*[a-zA-Z!?])", "(", " ".join(str(text).split()))


def _comment_spans(text: str) -> list[tuple[int, int]]:
    """HTML comments. One that is never closed hides everything after it."""
    spans = []
    start = text.find("<!--")
    while start != -1:
        close = text.find("-->", start + 4)
        end = len(text) if close == -1 else close + 3
        spans.append((start, end))
        start = text.find("<!--", end)
    return spans


def _is_hidden(attrs: str) -> bool:
    """Whether the attributes hide the element, read as a browser reads them."""
    attrs = html.unescape(attrs)
    without_comments = _STYLE_COMMENT_RE.sub("", attrs)
    return any(_HIDDEN_ATTRS_RE.search(a) for a in (attrs, without_comments))


def _element_spans(text: str) -> list[tuple[int, int]]:
    """Elements a browser would not show, with everything nested inside them."""
    spans = []
    name, start, depth, in_drawing = "", 0, 0, False
    for tag in _TAG_RE.finditer(text):
        tag_name = tag.group("name").lower()
        attrs = tag.group("attrs")
        self_closed = attrs.endswith("/") and (
            tag_name in _DRAWINGS or (in_drawing and tag_name in _DRAWING_TAGS)
        )
        if tag_name in _VOID_TAGS or self_closed:
            continue
        if tag_name in _DRAWINGS:
            in_drawing = not tag.group("close")
        if depth:
            if tag_name == name:
                depth += -1 if tag.group("close") else 1
                if not depth:
                    spans.append((start, tag.end()))
        elif not tag.group("close") and (tag_name in _NEVER_SHOWN or _is_hidden(attrs)):
            name, start, depth = tag_name, tag.start(), 1
    if depth:
        spans.append((start, len(text)))
    return spans


def _strip_hidden(doc_id: str, body: str) -> tuple[str, list[Finding]]:
    """Remove hidden blocks until none are left, since removing one can form another."""
    findings: list[Finding] = []

    def remove(text: str, spans: list[tuple[int, int]]) -> str:
        kept, position = [], 0
        for start, end in spans:
            kept.append(text[position:start])
            position = end
            findings.append(
                Finding(
                    doc_id=doc_id,
                    kind=FindingKind.HTML_COMMENT,
                    excerpt=_excerpt(text[start : min(end, start + 4 * MAX_EXCERPT)]),
                    location="hidden text",
                )
            )
        return "".join(kept) + text[position:]

    for _ in range(MAX_PASSES):
        before = body
        body = remove(body, _comment_spans(body))
        body = remove(body, [m.span() for m in _MARKDOWN_COMMENT_RE.finditer(body)])
        body = remove(body, _element_spans(body))
        if body == before:
            break
    return body.replace("<!--", "("), findings


def _scan_injection(doc_id: str, text: str, location: str) -> list[Finding]:
    """Scan for injection phrases. They are signals, not the only defence."""
    plain = re.sub(r"^[ \t]*>[ \t>]*", "", text, flags=re.MULTILINE)  # quoted lines
    plain = unicodedata.normalize("NFKC", re.sub(r"[*_~`]", "", plain))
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
    return _WRAPPER_TAG_RE.sub(r"(\1", text), []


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
        # The prompts wrap document text in tags; the text must not close them.
        body=_WRAPPER_TAG_RE.sub(r"(\1", body),
        original_body=doc.body,
        age_days=doc.age_days,
        findings=findings,
        has_injection=any(f.kind == FindingKind.INJECTION_PHRASE for f in findings),
    )


def sanitise_all(docs: list[Document]) -> tuple[list[SanitisedDocument], list[Finding]]:
    """Sanitise all documents, returning cleaned docs and a flat findings list."""
    sanitised = [sanitise_document(doc) for doc in docs]
    return sanitised, [f for doc in sanitised for f in doc.findings]
