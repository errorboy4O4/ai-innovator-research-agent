"""Extract atomic facts from usable documents, checking each against its source.

A fact is kept only if its quote is in the document and its figures are in the quote. Code then
finds the passages that no fact quotes or uses, and the model reads those once more: on a first
reading it returns the figures and passes over much that has none.
"""

from __future__ import annotations

import logging
import re

from .config import PROMPTS_DIR, TEMPERATURE
from .entities import assign_entities
from .figures import MONTHS, NUMBER, normalise_text, strip_dates_and_tags, words_to_digits
from .llm import LLMError, call_llm_json
from .metrics import metric_key
from .models import (
    ExtractedFact,
    FactStatus,
    FactType,
    SanitisedDocument,
    SourceClass,
    TriageResult,
    Usability,
)
from .passages import Passage, plain_layout, unquoted_passages
from .triage import infer_company_name

logger = logging.getLogger(__name__)

_SUPERSEDED_WORDS = {"superseded", "restated", "revised", "corrected", "replaced", "outdated"}
# A document that replaces figures says so in words like these.
_CORRECTION_RE = re.compile(
    r"corrig|errat|restat|\brevis(?:ed|ion)|\bcorrect(?:ed|ion|ing)\b|supersed|\breplac"
    r"|re-?group|re-?class|(?:earlier|previously|originally|inadvertently|wrongly) "
    r"(?:reported|published|stated|disclosed|included)",
    re.IGNORECASE,
)
# "Figures have not been restated" is not a correction.
_NOT_CORRECTED_RE = re.compile(
    r"\b(?:not?|never|without|nor)\b(?: \w+){0,3} (?:restat|revis|correct|re-?group|re-?class)\w*",
    re.IGNORECASE,
)
# A split, bonus issue or consolidation changes the shares; the old terms were not wrong.
_SHARE_CHANGE_RE = re.compile(
    r"sub-?\s?divi|\b(?:stock|share) split|\bsplit (?:of|in)|\bbonus (?:issue|shares?)"
    r"|consolidation of (?:\w+ )?shares",
    re.IGNORECASE,
)
# "The toll went up from ₹40 to ₹45 from 1 July" is a new price. The old one was not wrong.
_NEW_PRICE_RE = re.compile(
    r"\bfrom\b[^.;]{0,20}\d[^;]{0,20}?\bto\b[^.;]{0,20}\d.*"
    rf"\b(?:with effect from|effective|from (?:\d{{1,2}} )?(?:{MONTHS}))\b",
    re.IGNORECASE | re.DOTALL,
)
_ERROR_RE = re.compile(r"corrig|errat|\berror|restat|\bcorrect|misstat|wrongly|inadvertent", re.I)
_LOSS_WORDS = re.compile(r"\bloss|negative|outflow|deficit")
_FALL_WORDS = re.compile(
    r"loss|negative|declin|decreas|down|fell|fall|contract|outflow|drop|deficit|lower|reduc"
)


def _load_prompt(*names: str) -> str:
    return "\n".join((PROMPTS_DIR / f"{n}.md").read_text(encoding="utf-8") for n in names)


def _quote_matches(quote: str, body: str) -> bool:
    """Whether the quote is a run of whole words and numbers in the document."""
    q = plain_layout(quote).rstrip(". ")
    if len(q) < 4 or not re.search(r"[^\W\d_]", q):
        return False
    text = plain_layout(body)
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


_RUPEE_RE = re.compile(r"\b(?:rs\.?|inr)\s*(?=\d)", re.IGNORECASE)
_SCALE_AFTER_RE = re.compile(
    r"\s*(lakh crores?|thousand crores?|crores?|cr|lakhs?|lacs?|millions?|mn|billions?|bn"
    r"|bps|basis points?|percentage points?|%|per ?cent)(?!\w)"
)
_SCALES = {
    "lakh crore": "lakh crore", "thousand crore": "thousand crore", "crore": "crore",
    "cr": "crore", "lakh": "lakh", "lac": "lakh", "million": "million", "mn": "million",
    "billion": "billion", "bn": "billion", "bps": "bps", "basis point": "bps",
    # "Fell by 2%" is often meant as 2 percentage points, so these two are not told apart.
    "percentage point": "%", "%": "%", "per cent": "%", "percent": "%",
}  # fmt: skip


# A value that is only a date: "31 May 2029", "May 2029".
_DATE_VALUE_RE = re.compile(
    rf"(?:\d{{1,2}}(?:st|nd|rd|th)? )?(?:{MONTHS})\.?,? (?:\d{{1,2}},? )?(\d{{4}})"
)


def _plain(text: str) -> str:
    """Lower-case text with one spelling for rupees and no thousands separators."""
    text = _RUPEE_RE.sub("\u20b9", normalise_text(text).lower())
    return re.sub(r"(?<=\d),(?=\d)", "", text)


def _numbers(text: str) -> set[float]:
    return {float(n) for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", _plain(text))}


def _named_scale(text: str) -> str | None:
    match = re.search(rf"(?<![a-z]){_SCALE_AFTER_RE.pattern}", text)
    if not match:
        return None
    name = match.group(1)
    return _SCALES.get(name) or _SCALES[name.removesuffix("s")]


def _value_problem(fact: ExtractedFact) -> str | None:
    """Why the fact's value does not follow from its quote, or None if it does."""
    quote, value = _plain(words_to_digits(fact.quote)), _plain(fact.value).strip()
    in_quote = _numbers(quote)
    # Numbers glued to letters in the quote ("Q3", "80MW") are still stated there.
    in_quote |= {float(n) for n in re.findall(r"\d+(?:\.\d+)?", quote)}
    # A bare 1950 with a money unit is an amount, not a year.
    is_amount = bool(fact.unit) and re.fullmatch(rf"[-+(\u20b9\s]*{NUMBER}\)?", value)
    if missing := _numbers(value if is_amount else strip_dates_and_tags(value)) - in_quote:
        return f"value {fact.value!r} is not in the quote ({sorted(missing)[0]:g})"

    # Dates are not figures, so the check above skips them. A wrong year still matters.
    date, years = _DATE_VALUE_RE.fullmatch(value), re.findall(r"\b(?:19|20)\d{2}\b", quote)
    if date and years and date.group(1) not in years:
        return f"date {fact.value!r} is not in the quote"

    number = re.search(NUMBER, value)
    if not number:
        return None
    # Every place the quote states this number: (text before it, text after it).
    places = [
        (quote[: m.start()], quote[m.end() :])
        for m in re.finditer(rf"(?<![\d.]){re.escape(number.group())}(?!\d|\.\d)", quote)
    ]
    return _scale_problem(fact, f"{value} {_plain(fact.unit)}", quote, places) or _sign_problem(
        fact, value, places
    )


def _scale_problem(
    fact: ExtractedFact, named: str, quote: str, places: list[tuple[str, str]]
) -> str | None:
    """Whether the fact's scale (crore, lakh, %, bps) differs from the quote's."""
    scale = _named_scale(named)
    if not scale or not places:
        return None
    beside = [_SCALE_AFTER_RE.match(after) for _, after in places]
    stated = {_named_scale(m.group()) for m in beside if m}
    if None in beside and scale not in stated:
        # A table states its scale once, in a heading, so look at the whole quote.
        stated = {s for s in _SCALES.values() if re.search(rf"\b{s}s?\b", quote)}
        stated -= {"%", "bps"}
    if stated and scale not in stated:
        return f"unit {fact.unit!r} contradicts the quote"
    return None


def _sign_problem(fact: ExtractedFact, value: str, places: list[tuple[str, str]]) -> str | None:
    """Whether a loss in the quote, "(71)" or "-71", is given as a plain 71."""
    if re.match(r"\W*[-(]", value) or not places:
        return None

    def negative(before: str, after: str) -> bool:
        # A dash that opens a line of text is a bullet: "- 14 new plants opened".
        if re.search(r"(?:^|\n)\s*-\s+$", before):
            if re.search(r"[a-z]{3}", _SCALE_AFTER_RE.sub(" ", after, count=1)):
                return False
        if re.search(r"(?<![\w.)])-\s?\u20b9?\s?$", before):
            return True
        # In a sentence "(21%)" is an aside; in a table row it is a negative.
        in_table = "|" in before or "|" in after
        closing = r"\s*%?\s*\)" if in_table else r"\s*\)"
        return bool(re.search(r"\(\s*\u20b9?\s*$", before) and re.match(closing, after))

    if not all(negative(*place) for place in places):
        return None
    described = f"{fact.metric} {fact.statement}".lower().replace("_", " ")
    described = re.sub(r"/\s*\(?loss\)?|\(loss\)", " ", described)
    is_change = "_change" in metric_key(fact)
    if (_FALL_WORDS if is_change else _LOSS_WORDS).search(described):
        return None
    return f"value {fact.value!r} drops the minus sign in the quote"


def _is_correction(fact: ExtractedFact, body: str) -> bool:
    """Whether the document can have corrected this figure, as the model says it did."""
    if _SHARE_CHANGE_RE.search(f"{fact.metric.replace('_', ' ')} {fact.statement} {fact.quote}"):
        return False
    return bool(_CORRECTION_RE.search(_NOT_CORRECTED_RE.sub(" ", body)))


def _is_old_price(fact: ExtractedFact) -> bool:
    """Whether the quote gives the figure as the one in force before a dated change."""
    return bool(_NEW_PRICE_RE.search(fact.quote)) and not _ERROR_RE.search(fact.quote)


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
    """The facts in a reply: a bare list, {"facts": [...], "terms": [...]}, or that in a list."""
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0] if {"facts", "terms"} & data[0].keys() else data
    if isinstance(data, dict):
        lists = [data.get(key) for key in ("facts", "terms")]
        data = [entry for part in lists if isinstance(part, list) for entry in part]
        data = [entry for i, entry in enumerate(data) if entry not in data[:i]]
    return data if isinstance(data, list) else []


def _parse_facts(doc_id: str, data: object, first: int = 1) -> list[ExtractedFact]:
    """Parse the LLM reply into facts. A missing optional field does not lose a fact."""
    facts = []
    for i, item in enumerate(_entries(data), start=first):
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
                entity=_text(item.get("entity")),
            )
        )
    return facts


def _check_facts(
    facts: list[ExtractedFact], doc: SanitisedDocument, triage: TriageResult
) -> list[ExtractedFact]:
    """The facts that the document supports, with their type and status put right."""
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
        if fact.status == FactStatus.SUPERSEDED and _is_old_price(fact):
            fact.status = FactStatus.CURRENT
            if not fact.period.lower().startswith(("before", "prior", "until")):
                fact.period = f"before the change, {fact.period}".rstrip(", ")
        if fact.status == FactStatus.SUPERSEDED and not _is_correction(fact, doc.body):
            logger.info("%s: '%s' is an older figure, not a corrected one", doc.id, fact.metric)
            fact.status = FactStatus.CURRENT
        kept.append(fact)
    return kept


def _is_new(fact: ExtractedFact, kept: list[ExtractedFact], passages: list[Passage]) -> bool:
    """Whether a fact of the second reading is from its passages and not known already."""
    quote, value = plain_layout(fact.quote).rstrip(". "), plain_layout(fact.value)
    texts = [plain_layout(p.text) for p in passages]
    if not any(quote in text or text.rstrip(". ") in quote for text in texts):
        return False
    statement = plain_layout(fact.statement).rstrip(". ")
    for other in kept:
        if statement == plain_layout(other.statement).rstrip(". "):
            return False
        known = plain_layout(other.quote).rstrip(". ")
        if value == plain_layout(other.value) and (known in quote or quote in known):
            return False
    return True


def _read_again(
    doc: SanitisedDocument, triage: TriageResult, kept: list[ExtractedFact], first: int
) -> tuple[list[ExtractedFact], int]:
    """Facts from the passages that the kept facts leave out, and how many entries were dropped.

    A failure here only means fewer facts, so it does not stop the run.
    """
    said = [f"{f.value} {f.statement} {f.period}" for f in kept]
    passages = unquoted_passages(doc.body, [f.quote for f in kept], said)
    if not passages or triage.source_class in (SourceClass.BLOG, SourceClass.PROMOTIONAL):
        return [], 0
    listed = "\n".join(
        f"- {' '.join(p.text.split())}"
        + (f"  (columns: {p.columns})" if p.columns else "")
        + (f"  (not used yet: {', '.join(p.dates)})" if p.dates else "")
        for p in passages
    )
    payload = f"{_build_payload(doc, triage)}\n\n<passages>\n{listed}\n</passages>"
    prompt = _load_prompt("extract", "extract_second")
    try:
        data = call_llm_json(prompt, payload, temperature=TEMPERATURE["extract"])
    except LLMError as e:
        logger.warning("%s: the second reading did not run: %s", doc.id, e)
        return [], 0
    facts = _check_facts(_parse_facts(doc.id, data, first), doc, triage)
    dropped = len(_entries(data)) - len(facts)
    new: list[ExtractedFact] = []
    for fact in facts:
        if _is_new(fact, kept + new, passages):
            new.append(fact)
    logger.info("%s: second reading of %d passages: %d new", doc.id, len(passages), len(new))
    return new, dropped


def extract_facts(doc: SanitisedDocument, triage: TriageResult) -> tuple[list[ExtractedFact], int]:
    """Extract facts from one document and check them against it.

    Returns the facts kept, and how many entries were dropped: unreadable, quoting text
    that is not in the document, or stating a value that is not in the quote.
    """
    data = call_llm_json(
        _load_prompt("extract"), _build_payload(doc, triage), temperature=TEMPERATURE["extract"]
    )
    entries = len(_entries(data))
    kept = _check_facts(_parse_facts(doc.id, data), doc, triage)
    dropped = entries - len(kept)
    new, dropped_again = _read_again(doc, triage, kept, first=entries + 1)
    kept, dropped = kept + new, dropped + dropped_again
    logger.info("%s: extracted %d facts (%d dropped)", doc.id, len(kept), dropped)
    return kept, dropped


def extract_all(
    docs: list[SanitisedDocument],
    triage_results: list[TriageResult],
    ticker: str = "",
) -> tuple[list[ExtractedFact], int]:
    """Extract facts from all usable documents, and note which are about another company."""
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

    industry = {t.doc_id for t in triage_results if t.is_industry}
    assign_entities(all_facts, docs, infer_company_name(docs, ticker), industry)
    return all_facts, total_dropped
