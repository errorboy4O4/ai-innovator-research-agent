"""Verify the generated brief: citations, figures, forbidden content, structure, tone."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable

from .config import (
    FORBIDDEN_AS_EVIDENCE,
    FORBIDDEN_PHRASES,
    PROMPTS_DIR,
    TEMPERATURE,
    WORD_LIMITS,
    WORD_TARGET,
)
from .entities import INDUSTRY
from .figures import (
    Figure,
    Quantity,
    figures_in,
    is_rate,
    quantity,
    units_agree,
    words_to_digits,
)
from .llm import LLMError, call_llm_json
from .materiality import (
    COMMON_WORDS,
    INVESTIGATION,
    PENDING_DEAL,
    REGULATOR,
    MaterialCategory,
    MaterialItem,
    ending_months,
)
from .matters import check_ended_matters
from .metrics import fact_quantity, is_denial, metric_key
from .models import ExtractedFact, Point, SourceClass, TriageResult, Usability, VerifiedFact
from .periods import canonical_period, months_in
from .sanitize import one_line

logger = logging.getLogger(__name__)

REQUIRED_HEADINGS = [
    "## 1. Snapshot",
    "## 2. Bull case",
    "## 3. Bear case",
    "## 4. Open questions",
    "## 5. Sources",
]
_HEADING_RE = re.compile(
    "^(" + "|".join(re.escape(h) for h in REQUIRED_HEADINGS) + r")[ \t]*$", re.MULTILINE
)
_TAG_RE = re.compile(r"\[[^\[\]]*\bS\d+\b[^\[\]]*\]")


def split_sections(brief: str) -> dict[int, str]:
    """Text of each numbered section, keyed 1 to 5."""
    matches = list(_HEADING_RE.finditer(brief))
    ends = [m.start() for m in matches[1:]] + [len(brief)]
    sections: dict[int, str] = {}
    for match, end in zip(matches, ends):
        number = int(match.group(1)[3])
        sections[number] = sections.get(number, "") + brief[match.end() : end]
    return sections


def cited_ids(text: str) -> set[str]:
    """Every source ID in a tag, alone or grouped: [S1] or [S1, S4]."""
    return {sid for tag in _TAG_RE.findall(text) for sid in re.findall(r"\bS\d+\b", tag)}


def body_text(brief: str) -> str:
    """The title and sections 1 to 4."""
    match = re.search(r"^## 5\. Sources", brief, re.MULTILINE)
    return brief[: match.start()] if match else brief


def count_words(brief: str) -> int:
    return len(re.sub(r"[#*|_\[\](){}]", " ", body_text(brief)).split())


# Abbreviations whose full stop does not end a sentence.
_ABBREVIATION_RE = re.compile(
    r"\b(Ltd|Pvt|M/s|Mr|Mrs|Ms|Dr|Smt|Shri|vs|No|Rs|approx|Inc|Co|e\.g|i\.e)\.(?=\s)", re.IGNORECASE
)
# Explanations of a unit, which contain numbers that are not claims about the company.
_UNIT_EXPLANATION_RE = re.compile(
    r"\b(?:1|one|a|100) (?:basis points?|bps?|percentage points?|crore|lakh|million)"
    r" ?(?:=|is|are|equals?|means?|makes?) ?[\u20b9]?(?:0\.01|1|one|10|100|1,00,000|100,000)"
    r"(?: ?(?:%|per ?cent|percentage points?|million|lakh|crore|rupees))?(?![\d.,]*\d)"
    r"|\b(?:one[- ]hundredths?|1/100(?:th)?) of (?:a|1|one) ?(?:%|per ?cent\w*)",
    re.IGNORECASE,
)


def _sentences(section: str) -> Iterable[str]:
    """Sentences of a section, each with the source tags that follow it."""
    for line in section.splitlines():
        line = line.strip()
        if not line or line.startswith("*As of"):
            continue
        if line.startswith("|"):
            yield line
            continue
        # A tag written after the full stop belongs to the sentence before it.
        line = re.sub(r"([.!?])\s*((?:\[[^\[\]]*\]\s*)+)\.?", r" \2\1 ", line)
        line = _ABBREVIATION_RE.sub(lambda m: m.group(1), line)
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z₹\"'(])", line):
            if part.strip():
                yield part.strip()


# --- code checks -----------------------------------------------------------------------


def check_headings(brief: str) -> list[str]:
    """All 5 required headings must exist once each, in order, with content."""
    issues = []
    found = [m.group(1) for m in _HEADING_RE.finditer(brief)]
    for heading in REQUIRED_HEADINGS:
        if heading not in found:
            issues.append(f"Missing heading: {heading}")
        elif found.count(heading) > 1:
            issues.append(f"Heading appears more than once: {heading}")
    if not issues and found != REQUIRED_HEADINGS:
        issues.append("Headings are out of order")
    if not issues:
        for number, text in split_sections(brief).items():
            if not text.strip():
                issues.append(f"Section is empty: {REQUIRED_HEADINGS[number - 1]}")
    return issues


def check_citations(brief: str, valid_ids: set[str]) -> list[str]:
    """Every source tag must resolve to a real source ID."""
    unknown = sorted(cited_ids(brief) - valid_ids)
    return [f"Citation [{sid}] does not resolve to any source" for sid in unknown]


def check_tags(brief: str) -> list[str]:
    """Sections 1-3: every line needs a source tag, and so does every sentence with a figure."""
    issues = []
    sections = split_sections(brief)
    for number in (1, 2, 3):
        section = sections.get(number, "")
        for line in section.splitlines():
            line = line.strip()
            if len(line) < 10 or line.startswith("*As of"):
                continue
            if line.startswith(("|", "#")) and not figures_in(line):
                continue
            if not cited_ids(line):
                issues.append(f"Untagged line in section {number}: '{line[:60]}...'")
                continue
            for sentence in _sentences(line):
                if figures_in(sentence) and not cited_ids(sentence):
                    issues.append(f"Untagged figure in section {number}: '{sentence[:80]}'")
    return issues


def check_forbidden_phrases(brief: str) -> list[str]:
    """No promotional phrases, outside the Sources table (publisher names may contain them)."""
    lines = [line for line in brief.splitlines() if not line.strip().startswith("|")]
    text = "\n".join(lines).lower()
    issues = [
        f"Forbidden phrase found: '{label}'"
        for label, pattern in FORBIDDEN_PHRASES
        if re.search(rf"\b(?:{pattern})\b", text)
    ]
    sections = split_sections(brief)
    evidence = "\n".join(sections.get(n, "") for n in (1, 2, 3)).lower()
    issues += [
        f"Forbidden phrase in sections 1-3: '{label}'"
        for label, pattern in FORBIDDEN_AS_EVIDENCE
        if re.search(rf"\b(?:{pattern})", evidence)
    ]
    return issues


# Labels from the writer's input that mean nothing to a reader.
_INTERNAL_RE = re.compile(
    r"(?<!raw )\bmaterial items?\b|\(preferred\b|\bverified facts?\b|\bfact table\b"
    r"|\b(?:payload|source_data|triage table)\b",
    re.IGNORECASE,
)


def check_internal_wording(brief: str) -> list[str]:
    """No labels from the data given to the writer."""
    found = dict.fromkeys(m.group().strip("(") for m in _INTERNAL_RE.finditer(body_text(brief)))
    return [f"Internal label in the brief; say it in plain words: '{label}'" for label in found]


_DATED_RE = re.compile(r"\b(?:19|20)\d\d\b|\bfy\s*'?\d\d|historical|at that time", re.IGNORECASE)


def check_source_use(brief: str, triage_results: list[TriageResult]) -> list[str]:
    """Sections 1-3 must not rest on excluded or promotional sources, or on old ones
    without saying how old the information is."""
    excluded = {t.doc_id for t in triage_results if t.usable == Usability.EXCLUDED}
    promotional = {
        t.doc_id
        for t in triage_results
        if t.source_class in (SourceClass.BLOG, SourceClass.PROMOTIONAL)
    }
    stale = {t.doc_id for t in triage_results if t.is_stale}
    issues = []
    sections = split_sections(brief)
    for number in (1, 2, 3):
        section = sections.get(number, "")
        cited = cited_ids(section)
        for sid in sorted(cited & excluded):
            issues.append(f"Excluded source {sid} cited as support in section {number}")
        for sid in sorted(cited & promotional - excluded):
            issues.append(f"Promotional source {sid} cited as support in section {number}")
        for sentence in _sentences(section):
            for sid in sorted(cited_ids(sentence) & stale):
                if not _DATED_RE.search(sentence):
                    issues.append(
                        f"Old source {sid} cited in section {number} without the date of its "
                        f"information: '{sentence[:80]}'"
                    )
    return issues


def check_all_sources_in_table(brief: str, all_ids: set[str]) -> list[str]:
    """Every document in the pack must have its own row in the Sources table."""
    match = re.search(r"^## 5\. Sources", brief, re.MULTILINE)
    if not match:
        return ["Sources section missing"]
    rows = re.findall(r"^\s*\|\s*[\[*]*(S\d+)\b", brief[match.start() :], re.MULTILINE)
    return [
        f"Source {sid} missing from Sources table"
        for sid in sorted(all_ids - set(rows), key=lambda s: int(s[1:]))
    ]


def check_word_count(brief: str) -> list[str]:
    """Body text must be within the word limits."""
    words = count_words(brief)
    low, high = WORD_LIMITS
    if low <= words <= high:
        return []
    aim_low, aim_high = WORD_TARGET
    if words < low:
        return [f"Brief is too short: {words} words (target {aim_low}-{aim_high})"]
    return [
        # Models count words badly, but they do follow limits on bullets.
        f"Brief is too long: {words} words (target {aim_low}-{aim_high}). Use at most 4 bullets "
        "in each section and at most 25 words in each bullet. Keep the material risks and drop "
        "the least important points"
    ]


_CATEGORY_TERMS = {
    MaterialCategory.AUDITOR_EVENT: r"auditor",
    MaterialCategory.RELATED_PARTY: r"related[- ]part|promoter|director|inter[- ]?corporate",
    MaterialCategory.CONTINGENT_LIABILITY: (
        r"contingent|(?:tax|gst|duty) .{0,20}demand|demand (?:order|notice)|show[- ]cause"
        r"|claim against|litigation|arbitration"
    ),
    MaterialCategory.ONE_OFF_ITEM: (
        r"one[- ]?off|one[- ]time|exceptional|non[- ]recurring|impairment|write[- ]?off|sale of"
    ),
    MaterialCategory.REGULATORY_ACTION: (
        rf"{REGULATOR}|{INVESTIGATION}|penalt|\bfined?\b|closure|warning|restrict|suspen"
    ),
    MaterialCategory.DEBT_COVENANT: r"covenant|\bdefault|lender",
    MaterialCategory.ACQUISITION: r"acqui|\bbought\b|merger|\bdeal\b",
    MaterialCategory.OUTSIDE_SHARE: r"non-?controlling|minority",
}


def _in_rupees(q: Quantity) -> Quantity:
    if q.kind != "inr" or q.value is None:
        return q
    return Quantity("inr", q.value * 1e7, q.tolerance * 1e7)


def states(figure: Figure, wanted: Quantity) -> bool:
    """Whether a figure in the brief is the wanted one, however it is written.

    A figure may be shown with fewer decimals than its source, but not more precisely.
    """
    q = figure.quantity
    # "₹12.4" and "₹12.4 per share" are the same figure, but rates are in plain rupees.
    if is_rate(q) or is_rate(wanted):
        q, wanted = _in_rupees(q), _in_rupees(wanted)
    if q.value is None or wanted.value is None:
        return False
    if figure.has_unit and wanted.kind not in ("", "none") and not units_agree(q, wanted):
        return False
    rounding = 1e-9 * max(1.0, abs(wanted.value))
    as_exact = q.tolerance >= wanted.tolerance * (1 - 1e-9)
    slack = max(q.tolerance, rounding) if as_exact else rounding
    return abs(abs(q.value) - abs(wanted.value)) <= slack * 1.0001


_NEGATION_RE = re.compile(r"\b(?:not|no|never|nil|without)\b")
_CLAUSE_END_RE = re.compile(r"[,;]|\b(?:but|and|while|although|though)\b")


def _states_in_words(fact: ExtractedFact, text: str) -> bool:
    """Whether one sentence, tagged with the fact's source, says what the fact says."""

    def words(s: str) -> set[str]:
        return set(re.findall(r"[a-z]{3,}", s.lower())) - COMMON_WORDS - {"not"}

    wanted, negative = words(fact.statement), bool(_NEGATION_RE.search(fact.statement.lower()))

    def agrees(sentence: str) -> bool:
        # "The notes fall due in March, but no loan is agreed" does not deny that they do.
        clause = max(_CLAUSE_END_RE.split(sentence), key=lambda c: len(wanted & words(c)))
        return negative in {bool(_NEGATION_RE.search(s.lower())) for s in (sentence, clause)}

    return bool(wanted) and any(
        fact.source_id in cited_ids(sentence)
        and len(wanted & words(sentence)) >= 0.6 * len(wanted)
        and agrees(sentence)
        for sentence in _sentences(text)
    )


def _gives_value(fact: ExtractedFact, text: str) -> bool:
    """Whether a sentence with the fact's source has its value, such as "12 years"."""
    value = fact.value.lower().split()
    value += [word for word in fact.unit.lower().split() if word not in value]
    pattern = r"[\s-]".join(re.escape(word.removesuffix("s")) + "s?" for word in value)
    return bool(re.search(r"\d", fact.value)) and any(
        re.search(rf"(?<![\w.,]){pattern}(?!\w)", sentence.lower())
        and fact.source_id in cited_ids(sentence)
        for sentence in _sentences(text)
    )


def states_date(text: str, source_ids: Iterable[str], month: tuple[int, int]) -> bool:
    """Whether a sentence with one of the sources names the month, as in "March 2025"."""
    return any(
        month in months_in(sentence) and cited_ids(sentence) & set(source_ids)
        for sentence in _sentences(text)
    )


# "₹20 crore (₹16 crore net of tax)"
NET_AMOUNT_RE = re.compile(r"₹\s?[\d,.]+ (?:crore|lakh),? (?=net of tax|after[- ]tax|post[- ]tax)")


def check_material_items(brief: str, items: list[MaterialItem]) -> list[str]:
    """Each material item must appear in the Bear case or Open questions: by its figure
    if it has one, otherwise by a term for its category or by its own words. For a deal that
    is not final, the brief must say so; a figure alone would make it look done."""
    sections = split_sections(brief)
    text = f"{sections.get(3, '')}\n{sections.get(4, '')}"
    figures = figures_in(text)
    issues = []
    for item in items:
        f = item.fact
        wanted = fact_quantity(f)
        if item.category == MaterialCategory.ENDING:
            found = any(states_date(text, [f.source_id], m) for m in ending_months(f))
        elif item.category == MaterialCategory.ACQUISITION and re.search(
            PENDING_DEAL, f.statement.lower()
        ):
            found = bool(re.search(rf"{PENDING_DEAL}|not (?:yet )?final", text.lower()))
        elif wanted.value is not None and figures_in(f"{f.value} {f.unit}"):
            same = [wanted]
            if NET_AMOUNT_RE.search(f.quote.lower()):  # before and after tax: either will do
                same += [g.quantity for g in figures_in(f.quote) if g.quantity.kind == "inr"]
            found = any(states(figure, q) for figure in figures for q in same)
        else:
            terms = _CATEGORY_TERMS.get(item.category)  # a pick of the model has none
            found = bool(terms and re.search(terms, text.lower()))
            found = found or _states_in_words(f, text)
            if item.category == MaterialCategory.KEY_FACT:
                found = found or _gives_value(f, text)
            found = found or any(states_date(text, [f.source_id], m) for m in months_in(f.value))
        if not found:
            issues.append(
                f"Material item missing from the Bear case and Open questions "
                f"({item.category.value}): {one_line(f.statement)[:300]} [{f.source_id}]"
            )
    return issues


def is_plain_count(figure: Figure) -> bool:
    """A small whole number without a unit: "3 plants", or 100 in an explanation."""
    value = figure.quantity.value
    return value is None or (
        not figure.has_unit and value == int(value) and (value <= 31 or value == 100)
    )


def check_points(brief: str, points: list[Point]) -> list[str]:
    """The facts of each point must stand in one bullet of sections 2 to 4, or 3 and 4 for a
    risk: two of its figures, or all its sources if it has fewer."""
    sections = split_sections(brief)
    issues = []
    for point in points:
        numbers = (3, 4) if point.is_risk else (2, 3, 4)
        lines = [line for n in numbers for line in sections.get(n, "").splitlines()]
        wanted = [f.quantity for f in figures_in(point.text) if not is_plain_count(f)]

        def covers(line: str) -> bool:
            if len(wanted) < 2:
                return set(point.source_ids) <= cited_ids(line)
            shown = figures_in(line)
            return sum(any(states(f, q) for f in shown) for q in wanted) >= 2

        if not any(map(covers, lines)):
            where = ""
            if point.is_risk:
                where = " of the Bear case or Open questions, not in the Bull case"
            issues.append(
                "Facts that belong together are missing or in separate bullets; say this in one "
                f"bullet{where}: {point.text} [{', '.join(point.source_ids)}]"
            )
    return issues


_RESULT_RE = re.compile(r"\b(?:profits?|pat|pbt|ebitda|earnings)\b")
_ROSE_RE = re.compile(
    r"\b(?:rose|risen|grew|grown|growth|up|increas\w+|improv\w+|higher|jump\w*)\b"
)
_ONE_OFF_RE = re.compile(r"\b(?:one-?\s?(?:off|time)|exceptional|without|excluding|includ\w+)\b")


def check_one_offs(brief: str, own_calcs: list[ExtractedFact]) -> list[str]:
    """Growth in profit that came from a one-off gain is not a strength, unless the same
    bullet says so."""
    fell = [c for c in own_calcs if c.fact_id.startswith("CALC_without_") and "fell" in c.statement]
    if not fell:
        return []
    return [
        f"Say in the same bullet that the growth came from a one-off gain ({fell[0].statement}), "
        f"or leave it out of the Bull case: '{line.strip()[:80]}'"
        for line in split_sections(brief).get(2, "").splitlines()
        if _RESULT_RE.search(line.lower())
        and _ROSE_RE.search(line.lower())
        and not _ONE_OFF_RE.search(line.lower())
    ]


def _same_quote(a: ExtractedFact, b: ExtractedFact) -> bool:
    words = [re.findall(r"\w+", f.quote.lower()) for f in (a, b)]
    return a.source_id == b.source_id and words[0] == words[1]


def known_quantities(fact: ExtractedFact, others: Iterable[ExtractedFact] = ()) -> list[Quantity]:
    """Every figure a fact supports: its value, and any other in its verified quote.

    A bare number in the value is in the fact's unit. So is the same number in the quote,
    often a table row that `others` quote too; without this, "7,350" would support that
    figure in any unit.
    """
    found = [fact_quantity(fact)]
    unit_known = set()
    for f in (fact, *(o for o in others if _same_quote(fact, o))):
        for figure in figures_in(words_to_digits(f.value)):
            if f is fact:
                bare = not figure.has_unit
                found.append(quantity(figure.text, f.unit) if bare else figure.quantity)
            if f.unit and not figure.has_unit:
                unit_known.add(figure.quantity.value)
    found += [
        f.quantity
        for f in figures_in(words_to_digits(fact.quote))
        if f.has_unit or f.quantity.value not in unit_known
    ]
    return [q for q in found if q.value is not None]


def check_figures(
    brief: str,
    facts: list[VerifiedFact],
    own_calcs: list[ExtractedFact],
) -> list[str]:
    """Every figure must come from the facts.

    Sections 1-3: from a current (or historical) fact of a source cited in the same
    sentence, or from one of our calculations, labelled as such. Open questions may also
    use figures that lost a conflict, still with the right source.
    """
    usable: dict[str, list[Quantity]] = {}
    by_source: dict[str, list[Quantity]] = {}
    for vf in facts:
        known = known_quantities(vf.fact, (other.fact for other in facts))
        by_source.setdefault(vf.fact.source_id, []).extend(known)
        if vf.preferred or vf.is_historical:
            usable.setdefault(vf.fact.source_id, []).extend(known)
    # Sections 1-3 may use a result, but not one worked out from a rejected figure, nor
    # the inputs: those need a tag and a preferred fact like any other figure.
    calculated = [
        quantity(c.value, c.unit) for c in own_calcs if "not preferred" not in c.statement
    ]
    # These are worked out from preferred figures only, and the amount is a result too.
    calculated += [
        f.quantity
        for c in own_calcs
        if c.fact_id.startswith(("CALC_without_", "CALC_needs_"))
        for f in figures_in(c.statement)
    ]
    in_calculations = [f.quantity for c in own_calcs for f in figures_in(c.statement)]
    all_usable = [q for known in usable.values() for q in known]
    everything = [q for known in by_source.values() for q in known]

    issues = []
    sections = split_sections(brief)
    for number in (1, 2, 3, 4):
        for sentence in _sentences(sections.get(number, "")):
            text = _UNIT_EXPLANATION_RE.sub(" ", sentence)
            sources = usable if number < 4 else by_source
            cited = [q for sid in cited_ids(sentence) for q in sources.get(sid, [])]
            if number == 4 and not cited_ids(sentence):
                cited = everything
            labelled = "our calculation" in sentence.lower()
            for figure in figures_in(text):
                if is_plain_count(figure):
                    continue
                where = f"in section {number}: '{sentence[:80]}'"
                if any(states(figure, q) for q in cited):
                    continue
                allowed = calculated if number < 4 else calculated + in_calculations
                if any(states(figure, q) for q in allowed):
                    if labelled or number == 4:
                        continue
                    issues.append(
                        f"Figure {figure.text} must be labelled (our calculation) {where}"
                    )
                elif any(states(figure, q) for q in (all_usable if number < 4 else everything)):
                    issues.append(f"Figure {figure.text} is not from the source cited {where}")
                elif any(states(figure, q) for q in everything):
                    issues.append(
                        f"Figure {figure.text} was replaced or rejected, but used {where}"
                    )
                else:
                    issues.append(f"Figure {figure.text} is not in the facts, {where}")
    return issues


_DENIES_RE = re.compile(
    r"\b(?:not|no|nor|never|neither|none|without|den(?:y|ies|ied)|less than|below|under)\b"
)


def check_denials(brief: str, facts: list[VerifiedFact]) -> list[str]:
    """A figure from "We do not hold 2% or more" must not become "holds 2%"."""
    denied = [vf.fact for vf in facts if is_denial(vf.fact)]
    others = [vf.fact for vf in facts if not is_denial(vf.fact)]
    if not denied:
        return []
    issues = []
    for line in "\n".join(split_sections(brief).get(n, "") for n in (1, 2, 3, 4)).splitlines():
        for sentence in _sentences(line):
            cited = cited_ids(sentence)
            if _DENIES_RE.search(sentence.lower()):
                continue
            for figure in figures_in(sentence):

                def given(f: ExtractedFact, figure: Figure = figure) -> bool:
                    return f.source_id in cited and states(figure, fact_quantity(f))

                source = next((f for f in denied if given(f)), None)
                if source and not any(given(f) for f in others):
                    issues.append(
                        f"The source of {figure.text} only says what is NOT so "
                        f"('{one_line(source.statement)[:200]}'); say it that way or leave it "
                        f"out: '{sentence[:80]}'"
                    )
    return issues


# Words in the name of a part that do not tell it from another part.
_PART_WORDS = set("and for the of state region zone segment division business company".split())


def _names_part(line: str, entity: str) -> bool:
    """Whether the line has a telling word of the name: "Kerala" of "Kerala state segment"."""
    words = re.findall(r"\w{2,}", entity.lower())
    telling = [w for w in words if w not in _PART_WORDS] or words
    return any(re.search(rf"\b{re.escape(w)}", line.lower()) for w in telling)


def _parts_with_a_total(
    facts: list[VerifiedFact], triage_results: list[TriageResult]
) -> list[ExtractedFact]:
    """Facts about a part, or another company, for which the company has a figure too: the
    same measure, period and kind of unit. Only these can be taken for the company's."""
    published = {t.doc_id: t.published for t in triage_results}

    def key(f: ExtractedFact) -> tuple:
        owner = re.sub(r"\W+", "_", f.entity.lower()).strip("_")
        metric = metric_key(f).removeprefix(f"{owner}_") if owner else metric_key(f)
        metric = metric.removeprefix("total_").removesuffix("_total")
        return metric, canonical_period(f.period, published.get(f.source_id)), fact_quantity(f).kind

    current = [vf.fact for vf in facts if fact_quantity(vf.fact).value is not None]
    totals = {key(f) for f in current if not f.entity}
    return [f for f in current if f.entity and f.entity != INDUSTRY and key(f) in totals]


def check_part_figures(
    brief: str, facts: list[VerifiedFact], triage_results: list[TriageResult]
) -> list[str]:
    """A figure for one state, segment or subsidiary must be given with its name.

    The figure is in the facts and its source is right, so `check_figures` accepts it even
    where the brief gives it as the whole company's.
    """
    parts = _parts_with_a_total(facts, triage_results)
    own = [vf.fact for vf in facts if not vf.fact.entity]
    owned = [vf.fact for vf in facts if vf.fact.entity]
    sections = split_sections(brief)
    issues = []
    for line in "\n".join(sections.get(n, "") for n in (1, 2, 3, 4)).splitlines():
        for sentence in _sentences(line):
            cited = cited_ids(sentence)
            for figure in figures_in(_UNIT_EXPLANATION_RE.sub(" ", sentence)):

                def given(f: ExtractedFact, figure: Figure = figure) -> bool:
                    return f.source_id in cited and states(figure, fact_quantity(f))

                owners = list(dict.fromkeys(f.entity for f in parts if given(f)))
                if (
                    owners
                    and not is_plain_count(figure)
                    and not any(given(f) for f in own)
                    and not any(_names_part(line, f.entity) for f in owned if given(f))
                ):
                    issues.append(
                        f"Figure {figure.text} is for {one_line(' or '.join(owners))} only, not "
                        f"the whole company; name it, or use the total: '{sentence[:80]}'"
                    )
    return issues


def code_verify(
    brief: str,
    triage_results: list[TriageResult],
    all_source_ids: set[str],
    material_items: list[MaterialItem] | None = None,
    facts: list[VerifiedFact] | None = None,
    own_calcs: list[ExtractedFact] | None = None,
    points: list[Point] | None = None,
) -> list[str]:
    """Run all code-based verification checks. Figures are checked when facts are given."""
    issues = check_headings(brief)
    issues += check_citations(brief, all_source_ids)
    issues += check_tags(brief)
    issues += check_forbidden_phrases(brief)
    issues += check_internal_wording(brief)
    issues += check_source_use(brief, triage_results)
    issues += check_word_count(brief)
    issues += check_all_sources_in_table(brief, all_source_ids)
    issues += check_material_items(brief, material_items or [])
    issues += check_points(brief, points or [])
    issues += check_one_offs(brief, own_calcs or [])
    if facts is not None:
        issues += check_figures(brief, facts, own_calcs or [])
        issues += check_part_figures(brief, facts, triage_results)
        issues += check_denials(brief, facts)
        issues += check_ended_matters(brief, facts)
    return issues


# --- critic and repair -----------------------------------------------------------------


def llm_critic(brief: str, evidence: str = "") -> list[str]:
    """Use the LLM critic to check tone, attribution, and unsupported claims.

    `evidence` is the data the writer worked from. Raises LLMError if there is no
    usable verdict: silence is not a pass.
    """
    prompt = (PROMPTS_DIR / "critic.md").read_text(encoding="utf-8")
    payload = f"Review this research brief:\n\n<brief>\n{brief}\n</brief>"
    if evidence:
        payload += f"\n\nThe data the writer was given:\n\n<evidence>\n{evidence}\n</evidence>"
    reply = call_llm_json(prompt, payload, temperature=TEMPERATURE["critic"])
    if isinstance(reply, list) and len(reply) == 1:
        reply = reply[0]
    if not isinstance(reply, dict) or not isinstance(reply.get("defects"), list):
        raise LLMError("the reply was not in the expected format")
    defects = [str(d).strip() for d in reply["defects"] if d and str(d).strip()]
    if not defects and reply.get("passed") is not True:
        return ["The critic rejected the brief without giving a reason"]
    return defects


def verify_and_repair(
    brief: str,
    triage_results: list[TriageResult],
    all_source_ids: set[str],
    repair_fn: Callable[[str, list[str]], str],
    max_repairs: int = 2,
    material_items: list[MaterialItem] | None = None,
    facts: list[VerifiedFact] | None = None,
    own_calcs: list[ExtractedFact] | None = None,
    evidence: str = "",
    points: list[Point] | None = None,
) -> tuple[str, list[str], int]:
    """Check the brief and ask for repairs. Returns (best draft, its open issues, repairs).

    The best draft has the fewest code issues, then the fewest critic issues. If the
    critic could not run, that is reported as an issue: the brief was not fully checked.
    """
    best: tuple[tuple[int, int], str, list[str]] | None = None
    repairs = 0
    while True:
        code_issues = code_verify(
            brief, triage_results, all_source_ids, material_items, facts, own_calcs, points
        )
        unchecked: list[str] = []
        critic_issues: list[str] = []
        try:
            critic_issues = [f"Critic: {i}" for i in llm_critic(brief, evidence)]
        except LLMError as e:
            logger.warning("The critic did not run: %s", e)
            unchecked = [f"The critic did not run, so tone and attribution are unchecked: {e}"]

        to_fix = code_issues + critic_issues
        score = (len(code_issues), len(critic_issues) + len(unchecked))
        if best is None or score < best[0]:
            best = (score, brief, to_fix + unchecked)
        if not to_fix:
            logger.info("No defects to repair in draft %d", repairs + 1)
            break
        logger.warning("Draft %d has %d issues", repairs + 1, len(to_fix))
        for issue in to_fix:
            logger.warning("  - %s", issue)
        if repairs == max_repairs:
            break
        try:
            brief = repair_fn(brief, to_fix)
        except LLMError as e:
            logger.warning("Repair failed, keeping the best draft so far: %s", e)
            break
        repairs += 1

    return best[1], best[2], repairs
