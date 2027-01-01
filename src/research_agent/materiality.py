"""Pick out material items that a brief must not leave out.

A fact table can hold 100+ facts, and the writer only has room for a few bullets.
Items that change how a reader should judge the company (related-party transactions,
one-off gains, contingent liabilities, loan covenants, acquisitions, regulatory action,
auditor events) are selected
here in code, passed to the writer in their own section, and checked in the brief.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Set
from dataclasses import dataclass
from datetime import date
from enum import Enum

from .config import SOURCE_PRIORITY
from .entities import INDUSTRY
from .figures import MONTHS, quantity
from .metrics import fact_quantity, metric_key
from .models import (
    ExtractedFact,
    FactStatus,
    FactType,
    Reliability,
    SourceClass,
    TriageResult,
    Usability,
)
from .periods import canonical_period, recency

logger = logging.getLogger(__name__)


class MaterialCategory(str, Enum):
    AUDITOR_EVENT = "auditor_event"
    RELATED_PARTY = "related_party"
    CONTINGENT_LIABILITY = "contingent_liability"
    ONE_OFF_ITEM = "one_off_item"
    REGULATORY_ACTION = "regulatory_action"
    DEBT_COVENANT = "debt_covenant"
    ACQUISITION = "acquisition"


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

# A deal that has been announced but may not happen.
PENDING_DEAL = (
    r"non-?binding|term sheet|letter of intent|due diligence"
    r"|no definitive agreement|definitive agreement[^.]{0,30}\bnot\b"
)
_BOUGHT_RE = re.compile(r"\bacqui(?:red|sition)\b|\bbought\b")

# Ordinary business that the model has labelled as one of these. A label is overruled only
# by such words, because a deal with an insider may be described without naming the link.
_NOT_THE_FLAG = {
    MaterialCategory.RELATED_PARTY: re.compile(
        r"(?:sales?|sold|supplie[ds]|dispatch\w*) to (?:its |the |our )?(?:\w+ )?"
        r"(?:dealers?|distributors?|franchis\w+|retailers?|customers?|stores?|outlets?)\b"
    ),
    MaterialCategory.ACQUISITION: re.compile(
        r"shares? (?:were |was )?(?:allotted|issued)|rights issue|\bipo\b|bonus issue"
        r"|(?:institutional?|institutions|private) placement|preferential (?:issue|allotment)"
    ),
}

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
    (
        MaterialCategory.DEBT_COVENANT,
        re.compile(
            r"covenant|event of default"
            r"|\bdefault(?:ed)?\b[^.]{0,40}\b(?:loans?|debt|interest|repay\w*|lenders?)\b"
            r"|\b(?:loans?|lenders?|banks?)\b[^.]{0,60}"
            r"\b(?:not (?:more|less|above|below)|at most|at least|maximum|minimum)\b"
        ),
    ),
    (
        MaterialCategory.ACQUISITION,
        re.compile(rf"{PENDING_DEAL}|\bacquisition (?:cost|price|value|consideration)\b"),
    ),
]
# Routine statements that use the same words.
_ROUTINE_RE = re.compile(
    r"auditors?'? remuneration|audit fees?|auditors? (?:was |were )?re-?appoint"
    r"|re-?appoint\w*[^.;]{0,60}auditors?"
    r"|(?:auditors?\b[^.;]{0,40})?\bun(?:modified|qualified) (?:audit )?opinion"
    r"|\b(?:no|nil|without|excluding|before) (?:any )?(?:exceptional|one[- ]?off|one[- ]time"
    r"|non[- ]recurring|penalt|contingent|related|default)"
)
_CATEGORY_ORDER = [c for c, _ in _PATTERNS]
_PROMOTIONAL_CLASSES = {SourceClass.BLOG, SourceClass.PROMOTIONAL}
_COMPANY_CLASSES = {SourceClass.OFFICIAL_FILING, SourceClass.OFFICIAL_TRANSCRIPT}
_RESULT_RE = re.compile(r"(?:^|_)(?:revenue|ebitda|profit_after_tax)(?:_contribution)?$")
MAX_ITEMS = 8


def _is_contribution(fact: ExtractedFact, acquired: Set[str]) -> bool:
    """Whether the fact is the revenue or profit of a business the company bought. Growth
    that includes it cannot be judged without this figure."""
    return fact.entity in acquired and bool(_RESULT_RE.search(metric_key(fact)))


def categorise(fact: ExtractedFact, acquired: Set[str] = frozenset()) -> MaterialCategory | None:
    """Category from the extraction flag if it names one, otherwise from keywords.

    Keywords are still checked when the flag is "none": the model sometimes misses an
    item, and missing one matters more than listing one too many. `acquired` holds the
    businesses that the pack says were bought.
    """
    if _is_contribution(fact, acquired):
        return MaterialCategory.ACQUISITION
    flag = re.sub(r"[\s-]+", "_", fact.flag.strip().lower())
    text = f"{fact.metric.replace('_', ' ')}. {fact.statement}".lower()
    if flag in {c.value for c in MaterialCategory}:
        category = MaterialCategory(flag)
        overruled = _NOT_THE_FLAG.get(category)
        if not overruled or not overruled.search(text):
            return category
    text = _ROUTINE_RE.sub(" ", text)
    found = next((category for category, pattern in _PATTERNS if pattern.search(text)), None)
    if not found and fact.entity and _BOUGHT_RE.search(text) and fact_quantity(fact).kind == "inr":
        return MaterialCategory.ACQUISITION  # the price of a named business
    return found


def _acquired_businesses(facts: list[ExtractedFact]) -> set[str]:
    return {
        f.entity
        for f in facts
        if f.entity and _BOUGHT_RE.search(f"{f.metric.replace('_', ' ')} {f.statement}".lower())
    }


def _deal_rank(fact: ExtractedFact, acquired: Set[str]) -> int:
    """What a bought business added, then deals that are not final, then prices paid."""
    if _is_contribution(fact, acquired):
        return 0
    return 1 if re.search(PENDING_DEAL, fact.statement.lower()) else 2


def _eligible(fact: ExtractedFact, triage: TriageResult | None) -> bool:
    return (
        triage is not None
        and triage.usable != Usability.EXCLUDED
        and triage.source_class not in _PROMOTIONAL_CLASSES
        and triage.reliability != Reliability.LOW
        and not triage.is_stale
        and fact.fact_type not in {FactType.PROMOTIONAL_CLAIM, FactType.OWN_CALCULATION}
        and fact.status != FactStatus.SUPERSEDED
        and fact.entity != INDUSTRY
    )


COMMON_WORDS = set(
    "the a an of to for in on and was were is are be by with from its it has had that this as at "
    "company crore lakh received order amount limited ltd".split()
)


def _words(fact: ExtractedFact) -> set[str]:
    text = f"{fact.metric.replace('_', ' ')} {fact.statement}".lower()
    return set(re.findall(r"[a-z]{3,}", text)) - COMMON_WORDS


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


_PERIOD_WORDS = set("previous prior last year quarter half ago earlier ended".split()) | set(
    MONTHS.split("|")
)


def _is_comparative(old: MaterialItem, new: MaterialItem, published: date | None) -> bool:
    """Whether one item is only the earlier-period column beside the other: the same line
    of the same document, described in the same words."""
    a, b = old.fact, new.fact
    if a.source_id != b.source_id or metric_key(a) != metric_key(b):
        return False
    before, after = (recency(canonical_period(f.period, published)) for f in (a, b))
    same_length = before[0] == after[0] != 0
    return same_length and before < after and not (_words(a) ^ _words(b)) - _PERIOD_WORDS


def find_material_items(
    facts: list[ExtractedFact],
    triage_results: list[TriageResult],
) -> tuple[list[MaterialItem], list[MaterialItem]]:
    """Material items from usable, current, non-promotional sources, deduplicated.

    Returns (items that must appear, items left out for space). Space is shared between
    categories, and within one the most authoritative source comes first. Zero amounts and
    earlier-period comparatives are not items. A deal counts only if the company itself has
    disclosed it, because press reports of deals are often wrong.
    """
    triage_by_id = {t.doc_id: t for t in triage_results}
    eligible = [f for f in facts if _eligible(f, triage_by_id.get(f.source_id))]
    eligible.sort(key=lambda f: SOURCE_PRIORITY[triage_by_id[f.source_id].source_class.value])

    acquired = _acquired_businesses(eligible)

    by_category: dict[MaterialCategory, list[MaterialItem]] = {c: [] for c in _CATEGORY_ORDER}
    for fact in eligible:
        source_class = triage_by_id[fact.source_id].source_class
        category = categorise(fact, acquired)
        if category == MaterialCategory.RELATED_PARTY and source_class == SourceClass.THIRD_PARTY:
            # A broker's own stake or fees get this flag too, so the words must agree with it.
            category = categorise(fact.model_copy(update={"flag": ""}), acquired)
        if category is None or fact_quantity(fact).value == 0:
            continue
        if category == MaterialCategory.ACQUISITION and source_class not in _COMPANY_CLASSES:
            continue
        item = MaterialItem(fact=fact, category=category)
        if not any(_same_item(item, kept) for kept in by_category[category]):
            by_category[category].append(item)

    for category, group in by_category.items():
        by_category[category] = [
            item
            for item in group
            if not any(
                _is_comparative(item, other, triage_by_id[item.fact.source_id].published)
                for other in group
            )
        ]
    by_category[MaterialCategory.ACQUISITION].sort(key=lambda i: _deal_rank(i.fact, acquired))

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
