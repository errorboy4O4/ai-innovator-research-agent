"""Extract atomic facts from usable documents, checking each against its source.

A fact is kept only if its quote is in the document and its figures are in the quote.
"""

from __future__ import annotations

import logging
import re

from .config import PROMPTS_DIR, TEMPERATURE
from .figures import NUMBER, normalise_text, strip_dates_and_tags
from .llm import call_llm_json
from .models import (
    ExtractedFact,
    FactStatus,
    FactType,
    SanitisedDocument,
    SourceClass,
    TriageResult,
    Usability,
)

logger = logging.getLogger(__name__)

_SUPERSEDED_WORDS = {"superseded", "restated", "revised", "corrected", "replaced", "outdated"}
# A document that replaces figures says so in words like these.
_CORRECTION_RE = re.compile(
    r"corrig|errat|restat|\brevis(?:ed|ion)|\bcorrect(?:ed|ion|ing)\b|supersed|\breplac"
    r"|re-?group|re-?class|(?:earlier|previously|originally|inadvertently|wrongly) "
    r"(?:reported|published|stated|disclosed|included)",
    re.IGNORECASE,
)
_NUMBER_WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split()
_LOSS_WORDS = re.compile(
    r"loss|negative|declin|decreas|down|fell|fall|contract|outflow|drop|deficit|lower|reduc"
)


def _load_prompt() -> str:
    return (PROMPTS_DIR / "extract.md").read_text(encoding="utf-8")


def _normalise(text: str) -> str:
    """Text with formatting removed, so a quote can be compared with its source.

    Only layout changes: markdown marks, table bars, spacing, dash and quote styles,
    thousands separators, and case. Words, digits, signs and brackets are kept.
    """
    text = normalise_text(text)
    text = re.sub(r"^[ \t]*>+", " ", text, flags=re.MULTILINE)
    text = re.sub(r"[*_`]", "", text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"[|#:;,]", " ", text)
    text = re.sub(r"\u20b9\s+", "\u20b9", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _quote_matches(quote: str, body: str) -> bool:
    """Whether the quote is a run of whole words and numbers in the document."""
    q = _normalise(quote).rstrip(". ")
    if len(q) < 4 or not re.search(r"[^\W\d_]", q):
        return False
    text = _normalise(body)
    start = text.find(q)
    while start != -1:
        before, after = text[:start], text[start + len(q) :]
        cut_before = q[0].isalnum() and (
            re.search(r"\w$|\d\.$", before)
            # Starting inside "(71)" or "-71" would turn a loss into a profit.
            or (q[0].isdigit() and re.search(r"(?<!\d)[(-]\u20b9?$", before))
        )
        cut_after = q[-1].isalnum() and re.match(r"\w|\.\d", after)
        if not cut_before and not cut_after:
            return True
        start = text.find(q, start + 1)
    return False


def _numbers(text: str) -> set[float]:
    text = re.sub(r"(?<=\d),(?=\d)", "", normalise_text(text))
    return {float(n) for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", text)}


def _value_problem(fact: ExtractedFact) -> str | None:
    """Why the fact's value does not follow from its quote, or None if it does."""
    quote = normalise_text(fact.quote).lower()
    in_quote = _numbers(quote) | {
        float(i) for i, word in enumerate(_NUMBER_WORDS) if re.search(rf"\b{word}\b", quote)
    }
    # Numbers glued to letters in the quote ("Q3", "80MW") are still stated there.
    in_quote |= {float(n) for n in re.findall(r"\d+(?:\.\d+)?", quote.replace(",", ""))}
    missing = _numbers(strip_dates_and_tags(fact.value)) - in_quote
    if missing:
        return f"value {fact.value!r} is not in the quote"

    scales = ("lakh", "crore", "million", "billion")
    named = f"{fact.value} {fact.unit}".lower()
    in_unit = {s for s in scales if s in named}
    in_text = {s for s in scales if s in quote}
    if in_unit and in_text and not in_unit & in_text:
        return f"unit {fact.unit!r} contradicts the quote"

    # "(71)" and "-71" in a results table are losses, so a bare 71 misstates them.
    value = normalise_text(fact.value).strip()
    if re.fullmatch(rf"\u20b9?\s*{NUMBER}", value):
        number = re.escape(value.lstrip("\u20b9 ").replace(",", ""))
        plain = quote.replace(",", "")
        negative = re.search(rf"\(\u20b9?{number}\)|(?<![\w.)])-\s?\u20b9?{number}(?![\d.])", plain)
        positive = re.search(rf"(?<![\d.(-]){number}(?![\d.])", plain)
        described = f"{fact.metric} {fact.statement} {quote}".lower()
        if negative and not positive and not _LOSS_WORDS.search(described):
            return f"value {fact.value!r} drops the minus sign in the quote"
    return None


def _build_payload(doc: SanitisedDocument, triage: TriageResult) -> str:
    usability_note = ""
    if triage.usable == Usability.LIMITED:
        usability_note = (
            f"\nNOTE: This document has limited reliability ({triage.reason}). "
            "Extract facts but mark promotional claims as 'promotional_claim' type."
        )

    return f"""Document ID: {doc.id}
Source: {doc.source}
Published: {doc.published}
Source class: {triage.source_class.value}
Reliability: {triage.reliability.value}
{usability_note}

<document>
{doc.body}
</document>"""


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def _fact_type(value: object) -> FactType:
    """An unknown type becomes a claim to attribute, never a reported figure."""
    name = _text(value).lower().replace(" ", "_").replace("-", "_")
    if name == FactType.OWN_CALCULATION.value or name not in {t.value for t in FactType}:
        return FactType.MANAGEMENT_CLAIM
    return FactType(name)


def _entries(data: object) -> list:
    """The list of facts in a reply: a bare list, {"facts": [...]}, or that in a list."""
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0] if "facts" in data[0] else data
    if isinstance(data, dict):
        data = data.get("facts")
    return data if isinstance(data, list) else []


def _parse_facts(doc_id: str, data: object) -> list[ExtractedFact]:
    """Parse the LLM reply into facts. A missing optional field does not lose a fact."""
    facts = []
    for i, item in enumerate(_entries(data), start=1):
        if not isinstance(item, dict):
            logger.warning("%s: entry %d is not a fact: %r", doc_id, i, item)
            continue
        status = _text(item.get("status")).lower()
        facts.append(
            ExtractedFact(
                fact_id=f"{doc_id}_F{i}",
                source_id=doc_id,
                metric=_text(item.get("metric")) or "unspecified",
                value=_text(item.get("value")),
                unit=_text(item.get("unit")),
                period=_text(item.get("period")),
                fact_type=_fact_type(item.get("fact_type")),
                statement=_text(item.get("statement")) or _text(item.get("quote")),
                quote=_text(item.get("quote")),
                status=FactStatus.SUPERSEDED if status in _SUPERSEDED_WORDS else FactStatus.CURRENT,
                flag=_text(item.get("flag")),
            )
        )
    return facts


def extract_facts(doc: SanitisedDocument, triage: TriageResult) -> tuple[list[ExtractedFact], int]:
    """Extract facts from one document and check them against it.

    Returns the facts kept, and how many entries were dropped: unreadable, quoting text
    that is not in the document, or stating a value that is not in the quote.
    """
    data = call_llm_json(
        _load_prompt(), _build_payload(doc, triage), temperature=TEMPERATURE["extract"]
    )
    facts = _parse_facts(doc.id, data)
    kept: list[ExtractedFact] = []
    for fact in facts:
        problem = _value_problem(fact)
        if not _quote_matches(fact.quote, doc.body):
            problem = f"quote not found in document: {fact.quote!r}"
        if problem:
            logger.warning("%s: dropped fact '%s': %s", doc.id, fact.metric, problem)
            continue
        if triage.source_class in (SourceClass.BLOG, SourceClass.PROMOTIONAL):
            fact.fact_type = FactType.PROMOTIONAL_CLAIM
        if fact.status == FactStatus.SUPERSEDED and not _CORRECTION_RE.search(doc.body):
            logger.info("%s: '%s' is an older figure, not a corrected one", doc.id, fact.metric)
            fact.status = FactStatus.CURRENT
        kept.append(fact)

    dropped = len(_entries(data)) - len(kept)
    logger.info("%s: extracted %d facts (%d dropped)", doc.id, len(kept), dropped)
    return kept, dropped


def extract_all(
    docs: list[SanitisedDocument],
    triage_results: list[TriageResult],
) -> tuple[list[ExtractedFact], int]:
    """Extract facts from all usable documents."""
    triage_by_id = {t.doc_id: t for t in triage_results}
    all_facts: list[ExtractedFact] = []
    total_dropped = 0

    for doc in docs:
        triage = triage_by_id.get(doc.id)
        if not triage or triage.usable == Usability.EXCLUDED:
            logger.info("%s: skipping (excluded)", doc.id)
            continue
        facts, dropped = extract_facts(doc, triage)
        all_facts.extend(facts)
        total_dropped += dropped

    return all_facts, total_dropped
