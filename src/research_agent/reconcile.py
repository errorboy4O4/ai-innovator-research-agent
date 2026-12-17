"""Reconcile facts: detect conflicts, apply priority rules, run arithmetic checks."""

from __future__ import annotations

import calendar
import logging
import re
from collections import defaultdict
from datetime import date

from .config import SOURCE_PRIORITY
from .models import (
    ConflictRecord,
    ExtractedFact,
    FactStatus,
    FactType,
    SourceClass,
    TriageResult,
    VerifiedFact,
)

logger = logging.getLogger(__name__)

# Metrics that represent current state, not historical data
STATE_METRICS = {
    "promoter_pledge",
    "promoter_holding",
    "shareholding",
    "share_price",
    "market_cap",
    "ownership",
    "fii_holding",
    "dii_holding",
    "public_holding",
}


_NUMBER_RE = re.compile(r"[-\u2212+]?\d[\d,]*(?:\.\d+)?")


def _parse_numeric(value: str) -> float | None:
    """First number in a string ("+3.4", "about 7", "\u20b92,310 crore", "\u221245")."""
    match = _NUMBER_RE.search(value or "")
    if not match:
        return None
    text = match.group().replace(",", "").replace("\u2212", "-")
    try:
        return float(text)
    except ValueError:
        return None


def _decimals(value: str) -> int:
    match = _NUMBER_RE.search(value or "")
    if not match or "." not in match.group():
        return 0
    return len(match.group().split(".")[1])


class Quantity:
    """A value normalised to a comparable kind and scale.

    kind: "inr" (rupees, in crore), "pct" (a percentage), "pp" (percentage points,
    including bps / 100), "days", "x" (times), or the raw unit text.
    tolerance: half of the last stated digit, so "about 7" and "6.8" compare equal.
    """

    def __init__(self, kind: str, value: float | None, tolerance: float):
        self.kind = kind
        self.value = value
        self.tolerance = tolerance

    def same_as(self, other: Quantity, magnitude_only: bool = False) -> bool:
        if self.value is None or other.value is None:
            return False
        a, b = (abs(self.value), abs(other.value)) if magnitude_only else (self.value, other.value)
        return abs(a - b) <= max(self.tolerance, other.tolerance) + 1e-9


def _quantity(fact: ExtractedFact) -> Quantity:
    unit = f"{fact.unit} {fact.value}".lower()
    value = _parse_numeric(fact.value)
    tolerance = 0.5 * 10 ** (-_decimals(fact.value))
    if "bps" in unit or "basis point" in unit:
        kind, scale = "pp", 0.01
    elif "percentage point" in unit or re.search(r"\b(pp|ppt|pts?)\b", unit):
        kind, scale = "pp", 1.0
    elif "%" in unit or "percent" in unit:
        kind, scale = "pct", 1.0
    elif "lakh crore" in unit:
        kind, scale = "inr", 100_000.0
    elif "thousand crore" in unit:
        kind, scale = "inr", 1_000.0
    elif "crore" in unit or re.search(r"\bcr\b", unit):
        kind, scale = "inr", 1.0
    elif "lakh" in unit:
        kind, scale = "inr", 0.01
    elif "day" in unit:
        kind, scale = "days", 1.0
    elif re.search(r"\b(x|times)\b", unit):
        kind, scale = "x", 1.0
    else:
        kind, scale = (fact.unit.strip().lower() or "none"), 1.0
    if value is not None:
        value *= scale
    return Quantity(kind, value, tolerance * scale)


_CHANGE_WORDS = {
    "growth", "yoy", "qoq", "change", "contraction", "expansion", "decline", "increase",
    "decrease", "rise", "fall", "drop", "improvement", "deterioration", "cagr",
}  # fmt: skip
_MONEY_METRICS = {"revenue", "ebitda", "profit_after_tax", "order_book"}


def _base_metric(m: str) -> str:
    if "share" in m or "portion" in m or "mix" in m:
        return m
    if "margin" in m:
        if "gross" in m:
            return "gross_margin"
        if "net" in m or "pat" in m:
            return "net_margin"
        return "ebitda_margin"
    if (
        any(k in m for k in ["revenue_from_operations", "total_revenue", "topline", "turnover"])
        or m == "revenue"
        or m.startswith("revenue_")
        or "sales" in m.split("_")
    ):
        return "revenue"
    if "ebitda" in m:
        return "ebitda"
    if any(k in m for k in ["profit_after_tax", "net_profit"]) or "pat" in m.split("_"):
        return "profit_after_tax"
    if "pledge" in m:
        return "promoter_pledge"
    if "receivable" in m:
        return "receivable_days"
    if "order_book" in m or "order_backlog" in m:
        return "order_book"
    return m


def _canonical_metric(m: str, kind: str | None = None) -> str:
    """Canonical metric name. Changes (growth, bps moves) get a "_change" suffix so
    they are never compared with levels."""
    m = m.lower().replace("-", "_").replace(" ", "_")
    base = _base_metric(m)
    is_change = bool(_CHANGE_WORDS & set(m.split("_")))
    if kind == "pp" or (kind == "pct" and base in _MONEY_METRICS):
        is_change = True
    if is_change and not base.endswith("_change"):
        return f"{base}_change"
    return base


def _source_rank(triage: TriageResult) -> int:
    return SOURCE_PRIORITY.get(triage.source_class.value, 5)


_MONTH_NAMES = [
    "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec",
]  # fmt: skip
_MONTHS = _MONTH_NAMES  # kept for backwards compatibility
_MONTH_RE = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|november"
    r"|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b"
)
_YEAR_RE = re.compile(r"\b(20\d\d)\b")
_FY_RE = re.compile(r"fy\s*'?(\d{2,4})(?:\s*[-\u2013/]\s*(\d{2,4}))?")
_QUARTER_RE = re.compile(r"\bq([1-4])(?=\b|fy)")
_SPANS = [
    (re.compile(r"\b(9m|nine[- ]months?|9[- ]months?)\b"), "9m"),
    (re.compile(r"\b(h1|first half)\b"), "h1"),
    (re.compile(r"\b(h2|second half)\b"), "h2"),
    (re.compile(r"\b(half[- ]year(ly)?|six months|6 months)\b"), "half"),
]
# Indian fiscal quarters end in June, September, December and March.
_QUARTER_END_MONTH = {1: 6, 2: 9, 3: 12, 4: 3}


def _fy_suffix(year_text: str | int) -> str:
    """Two-digit fiscal-year suffix: '27' from '27', '2027' or 2027."""
    return f"{int(year_text) % 100:02d}"


def _fiscal_year(month: int, year: int) -> int:
    """Indian fiscal year (April to March) that a calendar month falls in."""
    return year + 1 if month >= 4 else year


def _latest_year_ending(month: int, ref: date) -> int:
    """Calendar year of the latest month-end of `month` on or before `ref`."""
    year = ref.year
    if date(year, month, calendar.monthrange(year, month)[1]) > ref:
        year -= 1
    return year


def _canonical_period(p: str, ref: date | None = None) -> str:
    """Normalise a period string to a comparable key.

    Uses the Indian fiscal year (April to March), so "Q1 FY27", "quarter ended
    30 June 2026" and "as of Jun 2026" all map to "q1 fy27". Spans are kept apart:
    "9m fy27", "h1 fy27" and "fy27" are different periods. A period with no year
    ("April-June quarter", "Q3") is resolved with `ref`, the document's publication
    date, to the latest such period ending on or before it. Anything else is returned
    lower-cased and unchanged.
    """
    s = p.lower().strip()
    span = next((name for pattern, name in _SPANS if pattern.search(s)), None)
    q = _QUARTER_RE.search(s)
    fy = _FY_RE.search(s)
    months = _MONTH_RE.findall(s)
    years = _YEAR_RE.findall(s)
    fy_text = (fy.group(2) or fy.group(1)) if fy else None

    end_month = _MONTH_NAMES.index(months[-1][:3]) + 1 if months else None
    if span == "half" and end_month:
        span = "h1" if end_month == 9 else "h2" if end_month == 3 else "half"

    if q and not span:
        quarter = int(q.group(1))
        if fy_text:
            return f"q{quarter} fy{_fy_suffix(fy_text)}"
        if ref and not years:
            month = _QUARTER_END_MONTH[quarter]
            return (
                f"q{quarter} fy{_fy_suffix(_fiscal_year(month, _latest_year_ending(month, ref)))}"
            )
        return s

    if span and fy_text:
        return f"{span} fy{_fy_suffix(fy_text)}"

    if end_month:
        if years:
            year = int(years[-1])
        elif ref:
            year = _latest_year_ending(end_month, ref)
        else:
            return s
        fiscal_year = _fy_suffix(_fiscal_year(end_month, year))
        if span:
            return f"{span} fy{fiscal_year}"
        quarter = (end_month - 4) % 12 // 3 + 1
        return f"q{quarter} fy{fiscal_year}"

    if fy_text:
        return f"fy{_fy_suffix(fy_text)}"

    return s


def _period_key(fact: ExtractedFact, published: dict[str, date] | None) -> str:
    ref = (published or {}).get(fact.source_id)
    return _canonical_period(fact.period, ref)


def _group_key(fact: ExtractedFact, published: dict[str, date] | None) -> tuple[str, str, str]:
    kind = _quantity(fact).kind
    return (_canonical_metric(fact.metric, kind), _period_key(fact, published), kind)


def group_facts_by_metric(
    facts: list[ExtractedFact],
    published: dict[str, date] | None = None,
) -> dict[tuple[str, str, str], list[ExtractedFact]]:
    """Group facts by canonical (metric, period, quantity kind).

    `published` maps source IDs to publication dates, used to resolve periods that
    have no year.
    """
    groups: dict[tuple[str, str, str], list[ExtractedFact]] = defaultdict(list)
    for fact in facts:
        groups[_group_key(fact, published)].append(fact)
    return groups


def _values_agree(facts: list[ExtractedFact], metric: str) -> bool:
    quantities = [_quantity(f) for f in facts]
    if all(q.value is not None for q in quantities):
        magnitude_only = metric.endswith("_change")
        return all(a.same_as(b, magnitude_only) for a in quantities for b in quantities)
    return len({f.value.strip().lower() for f in facts}) <= 1


def detect_conflicts(
    groups: dict[tuple[str, str, str], list[ExtractedFact]],
) -> list[tuple[str, str, list[ExtractedFact]]]:
    """Find groups whose values disagree beyond rounding (same metric, period and unit kind)."""
    conflicts = []
    for (metric, period, _kind), facts in groups.items():
        if len(facts) < 2:
            continue
        if not _values_agree(facts, metric):
            conflicts.append((metric, period, facts))
    return conflicts


def _preference_key(
    fact: ExtractedFact,
    triage_by_id: dict[str, TriageResult],
) -> tuple[int, bool, int]:
    """Source preference key for conflict resolution.
    1. Source priority rank (lower = higher authority)
    2. Staleness (False = fresh, True = stale; fresh preferred)
    3. Negative publication ordinal (more recent date preferred)
    """
    triage = triage_by_id[fact.source_id]
    pub_ordinal = triage.published.toordinal() if triage.published else 0
    return (_source_rank(triage), triage.is_stale, -pub_ordinal)


def _superseded_facts(
    facts: list[ExtractedFact],
    triage_by_id: dict[str, TriageResult],
) -> set[str]:
    """Facts that a correction has replaced.

    A fact is superseded if its own document marks it so, or if it repeats a value
    that a document of the same or later date marks as superseded (an earlier filing
    still showing the old figure).
    """
    out: set[str] = set()
    for flagged in facts:
        if flagged.status != FactStatus.SUPERSEDED:
            continue
        out.add(flagged.fact_id)
        flagged_date = triage_by_id[flagged.source_id].published or date.min
        old = _quantity(flagged)
        for f in facts:
            if f.fact_id == flagged.fact_id or f.status == FactStatus.SUPERSEDED:
                continue
            f_date = triage_by_id[f.source_id].published or date.min
            if f_date <= flagged_date and old.same_as(_quantity(f)):
                out.add(f.fact_id)
    return out


def resolve_conflict(
    metric: str,
    period: str,
    facts: list[ExtractedFact],
    triage_by_id: dict[str, TriageResult],
) -> ConflictRecord:
    """Resolve a conflict: corrected figures first, then source priority and recency."""
    superseded = _superseded_facts(facts, triage_by_id)
    candidates = [f for f in facts if f.fact_id not in superseded] or facts
    ranked = sorted(candidates, key=lambda f: _preference_key(f, triage_by_id))
    preferred = ranked[0]

    pref_triage = triage_by_id[preferred.source_id]
    is_primary = pref_triage.source_class in {
        SourceClass.OFFICIAL_FILING,
        SourceClass.OFFICIAL_TRANSCRIPT,
    }
    if superseded:
        old = ", ".join(
            sorted({f"{f.value} ({f.source_id})" for f in facts if f.fact_id in superseded})
        )
        reason = f"Corrected/restated figure; superseded values: {old}."
    elif is_primary:
        reason = "Higher-priority regulatory filing/primary source."
    else:
        reason = f"Higher authority tier ({pref_triage.source_class.value})."

    resolution = (
        f"Preferred {preferred.source_id} ({pref_triage.source_class.value}) "
        f"over alternatives. {reason}"
    )

    return ConflictRecord(
        metric=metric,
        period=period,
        facts=facts,
        preferred_fact_id=preferred.fact_id,
        resolution=resolution,
    )


def _parse_period_date(period_str: str) -> tuple[int, int]:
    """Extract a comparable (year, quarter_or_month) tuple from a period string."""
    p = period_str.lower().strip()
    yr = 0
    match_yr = re.search(r"\b(20\d\d)\b", p)
    if match_yr:
        yr = int(match_yr.group(1))
    else:
        match_fy = re.search(r"fy\s*(\d{2,4})", p)
        if match_fy:
            val = int(match_fy.group(1))
            yr = val if val > 2000 else 2000 + val

    sub = 0
    match_q = re.search(r"q([1-4])", p)
    if match_q:
        sub = int(match_q.group(1)) * 3
    else:
        months = [
            "jan",
            "feb",
            "mar",
            "apr",
            "may",
            "jun",
            "jul",
            "aug",
            "sep",
            "oct",
            "nov",
            "dec",
        ]
        for idx, mo in enumerate(months, start=1):
            if mo in p:
                sub = idx
                break
    return (yr, sub)


def _usable_for_checks(fact: ExtractedFact, metric: str, kind: str) -> bool:
    q = _quantity(fact)
    return (
        fact.status != FactStatus.SUPERSEDED
        and q.kind == kind
        and q.value is not None
        and _canonical_metric(fact.metric, q.kind) == metric
    )


def run_arithmetic_checks(
    facts: list[ExtractedFact],
    published: dict[str, date] | None = None,
) -> list[ExtractedFact]:
    """Cross-check figures using arithmetic: margin consistency, growth, tax demands.

    `published` maps source IDs to publication dates, used to resolve periods that
    have no year. Figures marked superseded by their own document are not used.
    """
    own_calcs: list[ExtractedFact] = []

    def period(f: ExtractedFact) -> str:
        return _period_key(f, published)

    # Check EBITDA margin consistency dynamically against reported margin facts
    ebitda_facts = [f for f in facts if _usable_for_checks(f, "ebitda", "inr")]
    revenue_list = [f for f in facts if _usable_for_checks(f, "revenue", "inr")]
    margin_facts = [f for f in facts if _usable_for_checks(f, "ebitda_margin", "pct")]

    for ebitda in ebitda_facts:
        for rev in revenue_list:
            if period(ebitda) != period(rev):
                continue
            ebitda_val = _quantity(ebitda).value
            rev_val = _quantity(rev).value
            if not (ebitda_val and rev_val and rev_val > 0):
                continue
            computed_margin = round(ebitda_val / rev_val * 100, 1)
            reported = [m for m in margin_facts if period(m) == period(ebitda)]
            if reported:
                rep_val = _quantity(reported[0]).value or 0.0
                matches = abs(computed_margin - rep_val) < 0.2
                match_note = (
                    f"matches reported {reported[0].value} margin"
                    if matches
                    else f"does not match reported {reported[0].value} margin"
                )
            else:
                match_note = f"computed margin {computed_margin}%"

            own_calcs.append(
                ExtractedFact(
                    fact_id=f"CALC_margin_{ebitda.fact_id}_{rev.fact_id}",
                    source_id=f"{ebitda.source_id},{rev.source_id}",
                    metric="ebitda_margin_check",
                    value=f"{computed_margin}%",
                    unit="%",
                    period=ebitda.period,
                    fact_type=FactType.OWN_CALCULATION,
                    statement=(
                        f"EBITDA margin computed as {ebitda.value} / {rev.value}"
                        f" = {computed_margin}% ({match_note})"
                    ),
                    quote="",
                )
            )

    # Check order book growth with chronological period sorting
    ob_facts = [f for f in facts if _usable_for_checks(f, "order_book", "inr")]
    if len(ob_facts) >= 2:
        values = [(f, _quantity(f).value) for f in ob_facts]
        values.sort(key=lambda x: _parse_period_date(x[0].period))
        old_f, old_v = values[0]
        new_f, new_v = values[-1]
        if old_v and old_v > 0 and new_v is not None:
            growth = round((new_v / old_v - 1) * 100, 1)
            own_calcs.append(
                ExtractedFact(
                    fact_id="CALC_ob_growth",
                    source_id=f"{old_f.source_id},{new_f.source_id}",
                    metric="order_book_growth_yoy",
                    value=f"{growth}%",
                    unit="%",
                    period=new_f.period,
                    fact_type=FactType.OWN_CALCULATION,
                    statement=(f"Order book growth: {new_f.value} / {old_f.value} - 1 = {growth}%"),
                    quote="",
                )
            )

    # Check tax/legal demand relative to profit (scale comparison)
    demand_facts = [
        f
        for f in facts
        if any(
            k in f.metric.lower() for k in ["gst", "tax_demand", "penalty", "contingent_liability"]
        )
        and f.status != FactStatus.SUPERSEDED
        and _quantity(f).kind == "inr"
        and _quantity(f).value is not None
    ]
    pat_facts = [f for f in facts if _usable_for_checks(f, "profit_after_tax", "inr")]
    if demand_facts and pat_facts:
        demand_f = demand_facts[0]
        pat_f = pat_facts[0]
        demand_val = _quantity(demand_f).value
        pat_val = _quantity(pat_f).value
        if demand_val and pat_val and pat_val > 0:
            ratio = round((demand_val / pat_val) * 100, 1)
            period_label = pat_f.period or "reported"
            clean_metric = (
                demand_f.metric.replace("_", " ").upper()
                if "gst" in demand_f.metric.lower()
                else demand_f.metric.replace("_", " ")
            )
            own_calcs.append(
                ExtractedFact(
                    fact_id=f"CALC_demand_pat_ratio_{demand_f.source_id}",
                    source_id=f"{demand_f.source_id},{pat_f.source_id}",
                    metric=f"{demand_f.metric}_to_pat_ratio",
                    value=f"{ratio}%",
                    unit="%",
                    period=demand_f.period,
                    fact_type=FactType.OWN_CALCULATION,
                    statement=(
                        f"{clean_metric} demand of {demand_f.value} represents approximately "
                        f"{ratio}% of {period_label} PAT ({pat_f.value}) "
                        f"(our calculation; scale comparison)"
                    ),
                    quote="",
                )
            )

    return own_calcs


def reconcile(
    facts: list[ExtractedFact],
    triage_results: list[TriageResult],
) -> tuple[list[VerifiedFact], list[ConflictRecord], list[ExtractedFact]]:
    """Reconcile all facts: detect conflicts, resolve them, run arithmetic checks."""
    triage_by_id = {t.doc_id: t for t in triage_results}
    published = {t.doc_id: t.published for t in triage_results if t.published}
    groups = group_facts_by_metric(facts, published)
    raw_conflicts = detect_conflicts(groups)

    conflicts: list[ConflictRecord] = []
    preferred_ids: set[str] = set()
    superseded: dict[str, str] = {}

    for metric, period, conflict_facts in raw_conflicts:
        record = resolve_conflict(metric, period, conflict_facts, triage_by_id)
        conflicts.append(record)
        preferred_ids.add(record.preferred_fact_id)
        for f in conflict_facts:
            if f.fact_id != record.preferred_fact_id:
                superseded[f.fact_id] = record.preferred_fact_id

    # Mark staleness for state-like metrics
    stale_ids: set[str] = set()
    for (metric, _period, _kind), group_facts in groups.items():
        if any(m in metric for m in STATE_METRICS):
            for f in group_facts:
                triage = triage_by_id.get(f.source_id)
                if triage and triage.is_stale:
                    stale_ids.add(f.fact_id)

    # Build verified facts
    verified: list[VerifiedFact] = []
    for fact in facts:
        is_preferred = (
            fact.fact_id in preferred_ids or fact.fact_id not in superseded
        ) and fact.status != FactStatus.SUPERSEDED
        is_historical = fact.fact_id in stale_ids
        vf = VerifiedFact(
            fact=fact,
            preferred=is_preferred and not is_historical,
            superseded_by=superseded.get(fact.fact_id),
            is_historical=is_historical,
        )
        verified.append(vf)

    own_calcs = run_arithmetic_checks(facts, published)

    logger.info(
        "Reconciled: %d facts, %d conflicts, %d own calculations",
        len(verified),
        len(conflicts),
        len(own_calcs),
    )
    return verified, conflicts, own_calcs
