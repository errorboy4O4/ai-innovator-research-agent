"""Pick out material items that a brief must not leave out.

A fact table can hold 100+ facts, and the writer only has room for a few bullets.
Items that change how a reader should judge the company (related-party transactions,
one-off gains, contingent liabilities, loan covenants, acquisitions, regulatory action,
auditor events, rights and debts that end soon, another owner's share of the profit) are
selected here in code, next to the facts that a model picked by importance (key_facts.py).
They are passed to the writer in their own section, and checked in the brief.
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
from .periods import canonical_period, months_in, recency

logger = logging.getLogger(__name__)


class MaterialCategory(str, Enum):
    AUDITOR_EVENT = "auditor_event"
    RELATED_PARTY = "related_party"
    CONTINGENT_LIABILITY = "contingent_liability"
    ONE_OFF_ITEM = "one_off_item"
    REGULATORY_ACTION = "regulatory_action"
    DEBT_COVENANT = "debt_covenant"
    ACQUISITION = "acquisition"
    ENDING = "ending"
    OUTSIDE_SHARE = "outside_share"
    KEY_FACT = "key_fact"  # picked by the model, never by a flag or a keyword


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
        r"(?:dealers?|distributors?|retailers?|customers?|stores?|outlets?)\b"
    ),
    MaterialCategory.ACQUISITION: re.compile(
        r"shares? (?:were |was )?(?:allotted|issued)|rights issue|\bipo\b|bonus issue"
        r"|(?:institutional?|institutions|private) placement|preferential (?:issue|allotment)"
    ),
}

# Statements that carry a flag or a keyword but report nothing that happened to the company.
_OPPOSED_RE = re.compile(r"\bagainst\b")
_VOTE_RE = re.compile(r"\bvotes?\b[^.;]*\b(?:for|against|cast|in favour)\b")
MAX_ROUTINE_OPPOSITION = 10  # percent of the votes
_ENCUMBERED_RE = re.compile(r"pledg|encumb|undertaking|non-?disposal|\bsecurity\b|\blien\b|lock")
_NOT_AN_EVENT = {
    MaterialCategory.AUDITOR_EVENT: re.compile(
        r"\b(?:payment|remuneration|pay|fees?) (?:to|of|for) (?:the )?(?:\w+ )?auditors?\b"
    ),
    MaterialCategory.RELATED_PARTY: re.compile(
        r"\bnot (?:a )?related (?:part|to (?:the |its |our |any )?"
        r"(?:company|promoters?|directors?|group|management)\b)"
    ),
    MaterialCategory.REGULATORY_ACTION: re.compile(  # a term of a contract
        r"\bpenalt\w+ [^.;]{0,30}\b(?:late|delay\w*) (?:deliver\w+|shipments?|supply|supplies"
        r"|completion|batch\w*)|\bpenalty clauses?\b"
    ),
    MaterialCategory.CONTINGENT_LIABILITY: re.compile(
        r"\bcapital (?:works?|commitments?|expenditure)\b|\bkey risks?\b"
    ),
}
# Words that make one of those statements an event after all.
_DISPUTED_RE = re.compile(
    r"\bclaim|disput|arbitrat|litigat|demand|resign|alleg|breach|default|\bfalse|\bunpaid\b"
    r"|\b(?:could|can|did|does|do|has|have)(?: not|n't|not)\b|\bunable\b|\bwithout\b"
)
# The company's own building work is not an acquisition.
_OWN_PROJECT_RE = re.compile(
    r"\bproject cost\b|\bcost of the project\b|\bcapital (?:works?|commitments?|expenditure)\b"
    r"|\bcapex\b|\bcommercial production\b|\bconstruction\b|\b(?:been|was|had) spent\b"
    r"|\bboard approved\b"
)
_DEAL_RE = re.compile(
    rf"{PENDING_DEAL}|\bacqui|\bbought\b|\bbuy\w*\b|\bpurchase|\bmerge|\btakeover|\bstake\b"
)
_STAKE_RE = re.compile(r"\bshares? held\b|\bvotes?\b|\bshareholding\b")
MAX_AGE_OF_ONE_OFF = 2  # years before the document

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
_CATEGORY_ORDER = list(MaterialCategory)
_PROMOTIONAL_CLASSES = {SourceClass.BLOG, SourceClass.PROMOTIONAL}
_COMPANY_CLASSES = {SourceClass.OFFICIAL_FILING, SourceClass.OFFICIAL_TRANSCRIPT}
_RESULT_RE = re.compile(r"(?:^|_)(?:revenue|ebitda|profit_after_tax)(?:_contribution)?$")
MAX_ITEMS = 8  # found by flags and keywords
MAX_WITH_PICKS = 12
MAX_ENDINGS = 4
ENDING_HORIZON_MONTHS = 36  # from the date of the document
MIN_OUTSIDE_SHARE = 0.05  # of the group's profit

# A right, benefit or limit that ends, or a debt that falls due.
_ENDING_RE = re.compile(
    r"\b(?:licen[cs]es?|leases?|concessions?|contracts?|agreements?|patents?|permits?|franchises?"
    r"|mandates?|exemptions?|benefits?|holiday|subsidy|refund|grants?|relief|lock(?:ed)?[- ]?in"
    r"|guarantees?|warranty|non-?compete)\b[^.;]*"
    r"\b(?:ends?|ending|expir\w+|laps\w+|up to|until|till|runs? (?:to|out)|falls? away)\b"
    r"|\b(?:debentures?|bonds?|notes?|loans?|borrowings?)\b[^.;]*"
    r"\b(?:due|matur\w+|repayable|repaid|repayment)\b"
    r"|\b(?:may|can)(?:not| not) (?:be sold|sell)\b"
)
_SHARE_SALE_RE = re.compile(
    r"lock(?:ed)?[- ]?in|(?:be sold|sell)\b[^.]*\bshares|shares\b[^.]*\bsold"
)
_RENEWED_RE = re.compile(r"\brenew(?:ed|al)\b")
_NOT_RENEWED_RE = re.compile(
    r"\b(?:not?|without|may|might|can|could|if|unless|until|option|right|talks|seek\w*|appl\w+)\b"
    r"[^.;]{0,40}\brenew"
)
_AGREEMENT_RE = re.compile(r"\b(agreement|contract|lease|licen[cs]e|concession|permit|franchise)")
_PERIOD_ENDING_RE = re.compile(r"\b(?:years?|quarters?|months|periods?) end(?:ing|ed|s)?\b")
_OUTSIDE_SHARE_RE = re.compile(
    r"(?:non-?controlling|minority)\b.*\b(?:profit|pat|earnings)\b"
    r"|\b(?:profit|pat|earnings)\b.*\b(?:non-?controlling|minority)\b"
)


def ending_months(fact: ExtractedFact) -> set[tuple[int, int]]:
    """The (month, year) at which the right or debt that the fact is about ends."""
    return months_in(fact.value) or months_in(fact.statement)


def _months_left(fact: ExtractedFact, published: date | None) -> int | None:
    """Months until the right or debt ends, if the fact is about one that ends soon."""
    text = f"{fact.metric.replace('_', ' ')}. {fact.statement}".lower()
    dates = ending_months(fact)
    if not published or not dates or not _ENDING_RE.search(_PERIOD_ENDING_RE.sub(" ", text)):
        return None
    left = min((y - published.year) * 12 + m - published.month for m, y in dates)
    return left if 0 <= left <= ENDING_HORIZON_MONTHS else None


def _ending_rank(fact: ExtractedFact, published: date | None) -> tuple[bool, int]:
    """What the business depends on first, then limits on selling shares; soonest first."""
    text = f"{fact.metric.replace('_', ' ')}. {fact.statement}".lower()
    return bool(_SHARE_SALE_RE.search(text)), _months_left(fact, published) or 0


def _is_renewed(fact: ExtractedFact, facts: list[ExtractedFact]) -> bool:
    """Whether the same document says that the agreement goes on under a renewed one."""

    def kinds(f: ExtractedFact) -> set[str]:
        return set(_AGREEMENT_RE.findall(f.statement.lower()))

    def last(f: ExtractedFact) -> tuple[int, int]:
        return max(((y, m) for m, y in ending_months(f)), default=(0, 0))

    def same_names(a: set[str], b: set[str]) -> bool:
        return not (a - b and b - a)

    return any(
        other.source_id == fact.source_id
        and _RENEWED_RE.search(other.statement.lower())
        and not _NOT_RENEWED_RE.search(other.statement.lower())
        and kinds(fact) & kinds(other)
        and same_names(_names(fact), _names(other))
        and last(other) > last(fact)
        for other in facts
    )


def _is_routine(fact: ExtractedFact, category: MaterialCategory, published: date | None) -> bool:
    """Whether the fact only looks like an item of its category."""
    text = fact.statement.lower()
    amount = fact_quantity(fact)
    if _VOTE_RE.search(text):
        share = amount.value if amount.kind == "pct" else None
        if share is None:
            return True  # a bare count of votes
        against = share if _OPPOSED_RE.search(text) else 100 - share
        return against <= MAX_ROUTINE_OPPOSITION
    if category == MaterialCategory.RELATED_PARTY and _STAKE_RE.search(text):
        return not _ENCUMBERED_RE.search(text)
    if category == MaterialCategory.ACQUISITION:
        return bool(_OWN_PROJECT_RE.search(text)) and not _DEAL_RE.search(text)
    if category == MaterialCategory.ONE_OFF_ITEM and published:
        dated = f"{fact.period} {fact.statement}"
        years = [int(y) for y in re.findall(r"\b20\d\d\b", dated)]
        years += [2000 + int(y) for y in re.findall(r"\bFY\s?'?(?:20)?(\d\d)\b", dated)]
        return bool(years) and max(years) < published.year - MAX_AGE_OF_ONE_OFF
    if category == MaterialCategory.REGULATORY_ACTION and amount.kind == "inr":
        return False  # a penalty of a known amount has been charged
    pattern = _NOT_AN_EVENT.get(category)
    return bool(pattern and pattern.search(text)) and not _DISPUTED_RE.search(text)


def _is_outside_share(
    fact: ExtractedFact, facts: list[ExtractedFact], published: dict[str, date | None]
) -> bool:
    """Whether the fact is a part of the group's profit that belongs to other owners, unless it
    is small."""

    def period(f: ExtractedFact) -> str:
        return canonical_period(f.period, published.get(f.source_id))

    amount = fact_quantity(fact)
    text = f"{fact.metric.replace('_', ' ')}. {fact.statement}".lower()
    if amount.kind != "inr" or not amount.value or not _OUTSIDE_SHARE_RE.search(text):
        return False
    group = [
        abs(q.value)
        for f in facts
        if metric_key(f) == "profit_after_tax" and not f.entity and period(f) == period(fact)
        if (q := fact_quantity(f)).kind == "inr" and q.value
    ]
    return not group or abs(amount.value) >= MIN_OUTSIDE_SHARE * max(group)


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
    if flag in {c.value for c in MaterialCategory if c != MaterialCategory.KEY_FACT}:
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


def _one_per_deal(items: list[MaterialItem]) -> list[MaterialItem]:
    """One entry for each deal, and one more for each further amount. When an agreement was
    signed or work begins needs no entry of its own."""

    def same(a: ExtractedFact, b: ExtractedFact) -> bool:
        return bool(_names(a, True) & _names(b) or _names(a) & _names(b, True))

    kept: list[MaterialItem] = []
    for item in items:
        f, amount = item.fact, fact_quantity(item.fact)
        same_deal = [k.fact for k in kept if same(k.fact, f)]
        new_amount = amount.kind == "inr" and not any(
            fact_quantity(k).kind == "inr" and amount.same_as(fact_quantity(k)) for k in same_deal
        )
        if not same_deal or new_amount or re.search(PENDING_DEAL, f.statement.lower()):
            kept.append(item)
    return kept


def usable_facts(
    facts: list[ExtractedFact], triage_results: list[TriageResult]
) -> list[ExtractedFact]:
    """The facts from sources that an item may rest on."""
    triage_by_id = {t.doc_id: t for t in triage_results}
    return [f for f in facts if _eligible(f, triage_by_id.get(f.source_id))]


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


_NAME_RE = re.compile(r"\b[A-Z][a-z]{3,}")


def _names(fact: ExtractedFact, first_word: bool = False) -> set[str]:
    """Names in the fact. The first word has a capital whether or not it is one."""
    statement = fact.statement if first_word else fact.statement.partition(" ")[2]
    found = {n.lower() for n in _NAME_RE.findall(f"{fact.entity} {statement}")}
    return found - COMMON_WORDS - set(MONTHS.split("|"))


def _same_item(a: MaterialItem, b: MaterialItem) -> bool:
    """Same category (or a pick of the model), same amount, and descriptions that share most of
    their words."""
    if a.category != b.category and MaterialCategory.KEY_FACT not in (a.category, b.category):
        return False
    if a.category == MaterialCategory.ENDING:
        na, nb = _names(a.fact), _names(b.fact)
        if ending_months(a.fact) != ending_months(b.fact) or (na - nb and nb - na):
            return False  # two leases may end on one day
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
    picks: list[ExtractedFact] | None = None,
) -> tuple[list[MaterialItem], list[MaterialItem]]:
    """Material items from usable, current, non-promotional sources, deduplicated.

    Returns (items that must appear, items left out for space). Space is shared between
    categories, and within one the most authoritative source comes first. The facts that the
    model picked have places of their own, so they never push out another item. Zero amounts and
    earlier-period comparatives are not items. A deal counts only if the company itself has
    disclosed it, because press reports of deals are often wrong.
    """
    triage_by_id = {t.doc_id: t for t in triage_results}
    eligible = [f for f in facts if _eligible(f, triage_by_id.get(f.source_id))]
    eligible.sort(key=lambda f: SOURCE_PRIORITY[triage_by_id[f.source_id].source_class.value])

    acquired = _acquired_businesses(eligible)
    published = {t.doc_id: t.published for t in triage_results}

    by_category: dict[MaterialCategory, list[MaterialItem]] = {c: [] for c in _CATEGORY_ORDER}
    for fact in eligible:
        source_class = triage_by_id[fact.source_id].source_class
        category = categorise(fact, acquired)
        if category == MaterialCategory.RELATED_PARTY and source_class == SourceClass.THIRD_PARTY:
            # A broker's own stake or fees get this flag too, so the words must agree with it.
            category = categorise(fact.model_copy(update={"flag": ""}), acquired)
        if category is None and _months_left(fact, published[fact.source_id]) is not None:
            category = MaterialCategory.ENDING
        if category is None and _is_outside_share(fact, eligible, published):
            category = MaterialCategory.OUTSIDE_SHARE
        if category is None or fact_quantity(fact).value == 0:
            continue
        if _is_routine(fact, category, published[fact.source_id]):
            continue
        if category == MaterialCategory.ENDING and _is_renewed(fact, eligible):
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
    deals = by_category[MaterialCategory.ACQUISITION]
    deals.sort(key=lambda i: _deal_rank(i.fact, acquired))
    by_category[MaterialCategory.ACQUISITION] = _one_per_deal(deals)
    endings = by_category[MaterialCategory.ENDING]
    endings.sort(key=lambda i: _ending_rank(i.fact, published[i.fact.source_id]))
    del endings[MAX_ENDINGS:]
    shares = by_category[MaterialCategory.OUTSIDE_SHARE]
    shares.sort(
        key=lambda i: recency(canonical_period(i.fact.period, published[i.fact.source_id])),
        reverse=True,
    )
    del shares[1:]

    # Take the first item of each category, then the second of each, and so on.
    in_turn = [
        group[i]
        for i in range(max(map(len, by_category.values())))
        for group in by_category.values()
        if i < len(group)
    ]
    chosen, left_out = in_turn[:MAX_ITEMS], in_turn[MAX_ITEMS:]
    for fact in picks or []:
        pick = MaterialItem(fact=fact, category=MaterialCategory.KEY_FACT)

        def same(item: MaterialItem, pick: MaterialItem = pick) -> bool:
            return item.fact is pick.fact or _same_item(pick, item)

        if any(map(same, chosen)):
            continue
        if len(chosen) < MAX_WITH_PICKS:
            chosen.append(pick)
            left_out = [item for item in left_out if not same(item)]
        elif not any(map(same, left_out)):
            left_out.append(pick)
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
