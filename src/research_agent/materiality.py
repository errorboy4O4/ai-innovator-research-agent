"""Pick out material items that a brief must not leave out.

A fact table can hold 100+ facts, and the writer only has room for a few bullets.
Items that change how a reader should judge the company (related-party transactions,
one-off gains, contingent liabilities, regulatory action, auditor events) are selected
here in code, passed to the writer in their own section, and checked in the brief.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import Enum

from .config import SOURCE_PRIORITY
from .figures import quantity
from .models import (
    ExtractedFact,
    FactStatus,
    FactType,
    Reliability,
    SourceClass,
    TriageResult,
    Usability,
)

logger = logging.getLogger(__name__)


class MaterialCategory(str, Enum):
    AUDITOR_EVENT = "auditor_event"
    RELATED_PARTY = "related_party"
    CONTINGENT_LIABILITY = "contingent_liability"
    ONE_OFF_ITEM = "one_off_item"
    REGULATORY_ACTION = "regulatory_action"


@dataclass
class MaterialItem:
    fact: ExtractedFact
    category: MaterialCategory


_DEALING = (
    r"(?:loans?|deposits?|advances?|guarantees?|lent|lend|transactions?|purchases?|payments?"
    r"|paid|rent|royalt\w+)"
)
_INSIDER = r"(?:promoters?|directors?|key managerial personnel|group compan\w+)"

# Indian regulators and tribunals, and general words for one.
REGULATOR = (
    r"(?:\b(?:sebi|rbi|cci|irdai|trai|cerc|dgca|cdsco|fssai|nppa|ngt|nclt|nclat|sfio)\b"
    r"|\bregulators?\b|\bregulatory\b|competition (?:commission|authority|regulator|law|act)"
    r"|anti-?trust|enforcement directorate|pollution control board)"
)
# "Under investigation", "an investigation into", but not "will investigate new markets".
INVESTIGATION = r"(?:\binvestigations?\b|\bprobes?\b|\b(?:being|was|were|is|are) investigated\b)"

# Checked in this order: the first match decides the category.
_PATTERNS: list[tuple[MaterialCategory, re.Pattern[str]]] = [
    (
        MaterialCategory.AUDITOR_EVENT,
        re.compile(
            r"auditor|emphasis of matter|qualified opinion|modified opinion|disclaimer of opinion"
        ),
    ),
    (
        MaterialCategory.RELATED_PARTY,
        re.compile(
            r"related[- ]part|inter[- ]?corporate (?:deposit|loan)|\bicd\b"
            # An insider counts only with a dealing, not a shareholding or a remark.
            rf"|\b{_DEALING}\b[^.]{{0,40}}\b(?:to|from|with|by)\b[^.]{{0,25}}\b{_INSIDER}"
            rf"|\b{_INSIDER}(?:'s)? (?:group )?(?:loans?|deposits?|advances?|guarantees?|rent)\b"
        ),
    ),
    (
        MaterialCategory.CONTINGENT_LIABILITY,
        re.compile(
            r"contingent liabilit|\b(?:tax|gst|duty|excise|customs)"
            r"(?: (?!boost|lift|cut|drove|driv|spur|hurt|help|improv|increas)\w+){0,2}"
            r" demand\b(?! for\b)"
            r"|demand (?:order|notice)|\bdemand (?:of|for) (?:₹|rs)|show[- ]cause"
            r"|litigation|claim against|arbitration"
        ),
    ),
    (
        MaterialCategory.ONE_OFF_ITEM,
        re.compile(
            r"exceptional|one[- ]?off|one[- ]time|non[- ]recurring|extraordinary (?:item|gain|loss)"
            r"|(?:gain|profit|loss) (?:on|from) (?:the )?(?:sale|disposal)|impairment|write[- ]?off"
        ),
    ),
    (
        MaterialCategory.REGULATORY_ACTION,
        re.compile(
            r"penalt|closure order|debarred|suspension of|ban on|\bfined\b|\bfine of\b"
            rf"|{REGULATOR}[^.]{{0,40}}"
            r"\b(?:action|order(?:ed)?|warning|notice|investigat\w+|restrict\w+|barred|directed)\b"
            rf"|{INVESTIGATION}(?: report)?[^.]{{0,40}}(?:\binto\b|{REGULATOR})|under investigation"
        ),
    ),
]
# Routine statements that use the same words.
_ROUTINE_RE = re.compile(
    r"auditors?'? remuneration|audit fees?|auditors? (?:was |were )?re-?appoint"
    r"|re-?appoint\w*[^.;]{0,60}auditors?"
    r"|(?:auditors?\b[^.;]{0,40})?\bun(?:modified|qualified) (?:audit )?opinion"
    r"|\b(?:no|nil|without|excluding|before) (?:any )?(?:exceptional|one[- ]?off|one[- ]time"
    r"|non[- ]recurring|penalt|contingent|related)"
)
_CATEGORY_ORDER = [c for c, _ in _PATTERNS]
_PROMOTIONAL_CLASSES = {SourceClass.BLOG, SourceClass.PROMOTIONAL}
MAX_ITEMS = 8


def categorise(fact: ExtractedFact) -> MaterialCategory | None:
    """Category from the extraction flag if it names one, otherwise from keywords.

    Keywords are still checked when the flag is "none": the model sometimes misses an
    item, and missing one matters more than listing one too many.
    """
    flag = re.sub(r"[\s-]+", "_", fact.flag.strip().lower())
    if flag in {c.value for c in MaterialCategory}:
        return MaterialCategory(flag)
    text = f"{fact.metric.replace('_', ' ')}. {fact.statement}".lower()
    text = _ROUTINE_RE.sub(" ", text)
    return next((category for category, pattern in _PATTERNS if pattern.search(text)), None)


def _eligible(fact: ExtractedFact, triage: TriageResult | None) -> bool:
    return (
        triage is not None
        and triage.usable != Usability.EXCLUDED
        and triage.source_class not in _PROMOTIONAL_CLASSES
        and triage.reliability != Reliability.LOW
        and not triage.is_stale
        and fact.fact_type not in {FactType.PROMOTIONAL_CLAIM, FactType.OWN_CALCULATION}
        and fact.status != FactStatus.SUPERSEDED
    )


_COMMON_WORDS = set(
    "the a an of to for in on and was were is are be by with from its it has had that this as at "
    "company crore lakh received order amount limited ltd".split()
)


def _words(fact: ExtractedFact) -> set[str]:
    text = f"{fact.metric.replace('_', ' ')} {fact.statement}".lower()
    return set(re.findall(r"[a-z]{3,}", text)) - _COMMON_WORDS


def _same_item(a: MaterialItem, b: MaterialItem) -> bool:
    """Same category, same amount, and descriptions that share most of their words."""
    if a.category != b.category:
        return False
    qa, qb = (quantity(i.fact.value, i.fact.unit) for i in (a, b))
    if (qa.value is None) != (qb.value is None):
        return False
    if qa.value is not None and not (qa.kind == qb.kind and qa.same_as(qb)):
        return False
    wa, wb = _words(a.fact), _words(b.fact)
    return len(wa & wb) >= 0.5 * max(1, min(len(wa), len(wb)))


def find_material_items(
    facts: list[ExtractedFact],
    triage_results: list[TriageResult],
) -> tuple[list[MaterialItem], list[MaterialItem]]:
    """Material items from usable, current, non-promotional sources, deduplicated.

    Returns (items that must appear, items left out for space). Space is shared between
    categories, and within one the most authoritative source comes first.
    """
    triage_by_id = {t.doc_id: t for t in triage_results}
    eligible = [f for f in facts if _eligible(f, triage_by_id.get(f.source_id))]
    eligible.sort(key=lambda f: SOURCE_PRIORITY[triage_by_id[f.source_id].source_class.value])

    by_category: dict[MaterialCategory, list[MaterialItem]] = {c: [] for c in _CATEGORY_ORDER}
    for fact in eligible:
        category = categorise(fact)
        if category is None:
            continue
        item = MaterialItem(fact=fact, category=category)
        if not any(_same_item(item, kept) for kept in by_category[category]):
            by_category[category].append(item)

    # Take the first item of each category, then the second of each, and so on.
    in_turn = [
        group[i]
        for i in range(max(map(len, by_category.values())))
        for group in by_category.values()
        if i < len(group)
    ]
    chosen, left_out = in_turn[:MAX_ITEMS], in_turn[MAX_ITEMS:]
    for item in left_out:
        logger.warning("Material item left out for space: %s", item.fact.statement)
    chosen.sort(key=lambda i: _CATEGORY_ORDER.index(i.category))
    return chosen, left_out


def select_material_items(
    facts: list[ExtractedFact],
    triage_results: list[TriageResult],
) -> list[MaterialItem]:
    """The material items that must appear in the brief."""
    return find_material_items(facts, triage_results)[0]
