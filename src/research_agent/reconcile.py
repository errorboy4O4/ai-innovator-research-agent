"""Reconcile facts: detect conflicts, apply priority rules, run arithmetic checks."""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import date

from .config import SOURCE_PRIORITY
from .figures import Quantity, display, parse_numeric, strip_dates_and_tags
from .metrics import fact_quantity, is_state_metric, metric_key, signed_quantity
from .models import (
    ConflictRecord,
    ExtractedFact,
    FactStatus,
    FactType,
    Reliability,
    TriageResult,
    VerifiedFact,
)
from .periods import canonical_period, recency, year_earlier

logger = logging.getLogger(__name__)

_parse_numeric = parse_numeric
_canonical_period = canonical_period

GroupKey = tuple[str, str, str]


def _quantity(fact: ExtractedFact) -> Quantity:
    return fact_quantity(fact)


def _show(fact: ExtractedFact) -> str:
    return display(fact.value, fact.unit)


def _period_key(fact: ExtractedFact, published: dict[str, date] | None) -> str:
    return canonical_period(fact.period, (published or {}).get(fact.source_id))


def group_facts_by_metric(
    facts: list[ExtractedFact],
    published: dict[str, date] | None = None,
) -> dict[GroupKey, list[ExtractedFact]]:
    """Group facts by canonical (metric, period, quantity kind).

    `published` maps source IDs to publication dates, used to resolve periods that
    have no year.
    """
    groups: dict[GroupKey, list[ExtractedFact]] = defaultdict(list)
    for fact in facts:
        key = (metric_key(fact), _period_key(fact, published), _quantity(fact).kind)
        groups[key].append(fact)
    return groups


def _is_worded(fact: ExtractedFact) -> bool:
    """Whether the value is a date or words, such as "no renewal clause"."""
    return not re.search(r"\d", strip_dates_and_tags(fact.value))


def _same_value(a: ExtractedFact, b: ExtractedFact) -> bool:
    both_current = a.status == b.status == FactStatus.CURRENT
    if both_current and a.source_id == b.source_id and (_is_worded(a) or _is_worded(b)):
        return True  # One document says two things under one name, such as two permit terms.
    (qa, known_a), (qb, known_b) = signed_quantity(a), signed_quantity(b)
    if qa.value is None or qb.value is None:
        return a.value.strip().lower() == b.value.strip().lower()
    # When only one source states a direction, only the size can be compared.
    magnitude_only = "_change" in metric_key(a) and not (known_a and known_b)
    if "_change" not in metric_key(a):
        qa, qb = _quantity(a), _quantity(b)
    return qa.same_as(qb, magnitude_only)


def _shares_of_one_whole(a: ExtractedFact, b: ExtractedFact) -> bool:
    """Whether one sentence gives both percentages and they make 100: two owners' shares."""
    qa, qb = _quantity(a), _quantity(b)
    return (
        a.source_id == b.source_id
        and a.quote == b.quote
        and qa.kind == qb.kind == "pct"
        and None not in (qa.value, qb.value)
        and abs(qa.value + qb.value - 100) <= qa.tolerance + qb.tolerance
    )


def detect_conflicts(
    groups: dict[GroupKey, list[ExtractedFact]],
) -> list[tuple[str, str, list[ExtractedFact]]]:
    """Find groups whose values disagree beyond rounding (same metric, period and unit kind)."""
    return [
        (metric, period, facts)
        for (metric, period, _kind), facts in groups.items()
        if any(
            not _same_value(a, b) and not _shares_of_one_whole(a, b)
            for i, a in enumerate(facts)
            for b in facts[i + 1 :]
        )
    ]


def _authority(triage: TriageResult) -> int:
    """Lower is stronger. A low-reliability document ranks below every other one."""
    rank = SOURCE_PRIORITY.get(triage.source_class.value, 9)
    return rank + 10 if triage.reliability == Reliability.LOW else rank


def _preference_key(
    fact: ExtractedFact,
    triage_by_id: dict[str, TriageResult],
) -> tuple:
    """Sort key for choosing between facts, best first.

    Source authority, then freshness, then publication date. For figures about the
    company as it is now (debt, pledge, capacity), freshness comes first. The last two
    items only make the order independent of how the facts were listed.
    """
    triage = triage_by_id[fact.source_id]
    published = triage.published.toordinal() if triage.published else 0
    stale_first = triage.is_stale and is_state_metric(metric_key(fact))
    return (
        stale_first,
        _authority(triage),
        triage.is_stale,
        -published,
        fact.source_id,
        len(fact.fact_id),  # F2 before F10: the order the document lists them in
        fact.fact_id,
    )


def _superseded_facts(
    facts: list[ExtractedFact],
    triage_by_id: dict[str, TriageResult],
) -> set[str]:
    """Facts that a correction has replaced.

    A fact is superseded if its own document marks it so, or if it repeats a value that
    a document of the same or later date marks as superseded (an earlier filing still
    showing the old figure). A document can only correct sources of equal or lower
    authority: a blog cannot restate a company's filing.
    """
    out: set[str] = set()
    for flagged in facts:
        if flagged.status != FactStatus.SUPERSEDED:
            continue
        out.add(flagged.fact_id)
        source = triage_by_id[flagged.source_id]
        for f in facts:
            other = triage_by_id[f.source_id]
            if (
                f.source_id != flagged.source_id
                and _authority(source) <= _authority(other)
                and (other.published or date.min) <= (source.published or date.min)
                and _same_value(flagged, f)
            ):
                out.add(f.fact_id)
    return out


_VERSION_RE = re.compile(
    r"_?(?:old|new|previous(?:ly)?|prior|earlier|original(?:ly)?|revised|corrected|restated"
    r"|updated|current|latest|reported)(?=_|$)"
)


def _named_replacement(
    old: ExtractedFact, facts: list[ExtractedFact], published: dict[str, date]
) -> ExtractedFact | None:
    """The corrected figure for a superseded one when the document's facts name them
    differently, as in "stock_old" and "stock_new"."""

    def name(fact: ExtractedFact) -> str:
        return _VERSION_RE.sub("", metric_key(fact)).strip("_")

    matches = [
        f
        for f in facts
        if f.source_id == old.source_id
        and f.status != FactStatus.SUPERSEDED
        and metric_key(f) != metric_key(old)
        and name(f) == name(old)
        and _period_key(f, published) == _period_key(old, published)
        and _quantity(f).kind == _quantity(old).kind
        and not _same_value(f, old)
    ]
    return matches[0] if len(matches) == 1 else None


def _unlabelled_adjusted(
    groups: dict[GroupKey, list[ExtractedFact]],
    triage_by_id: dict[str, TriageResult],
) -> dict[str, ExtractedFact]:
    """Facts that give an adjusted figure without saying so, with the fact that labels it.

    A broker's "EBITDA margin 14%" is not a rival to the reported 12% if the filing gives
    14% as the adjusted margin. The label must come from a source at least as strong, and
    the plain figure must itself be in the pack.
    """
    out: dict[str, ExtractedFact] = {}
    for (metric, period, kind), labelled in groups.items():
        if "adjusted_" not in metric:
            continue
        plain = groups.get((metric.replace("adjusted_", "", 1), period, kind), [])
        match = {}
        for f in plain:
            rank = _authority(triage_by_id[f.source_id])
            for a in labelled:
                if _authority(triage_by_id[a.source_id]) <= rank and _same_value(a, f):
                    match.setdefault(f.fact_id, a)
        reported = [f for f in plain if f.fact_id not in match]
        for f in plain:
            rank = _authority(triage_by_id[f.source_id])
            stronger = [r for r in reported if _authority(triage_by_id[r.source_id]) <= rank]
            if f.fact_id in match and stronger and not any(_same_value(f, r) for r in stronger):
                out[f.fact_id] = match[f.fact_id]
    return out


def _unclear_sources(facts: list[ExtractedFact]) -> set[str]:
    """Sources that give two different values for one measure and period. A document
    seldom contradicts itself, so its figures are probably for different things."""
    return {
        a.source_id
        for i, a in enumerate(facts)
        for b in facts[i + 1 :]
        if a.source_id == b.source_id and not _same_value(a, b)
    }


def _reason(best: TriageResult, runner_up: TriageResult) -> str:
    def name(t: TriageResult) -> str:
        return f"{t.doc_id}, {t.source_class.value.replace('_', ' ')}"

    if _authority(best) < _authority(runner_up):
        return f"Higher-ranked source ({name(best)}) over ({name(runner_up)})."
    if best.is_stale != runner_up.is_stale:
        return f"More current source than {runner_up.doc_id}."
    if best.published and runner_up.published and best.published > runner_up.published:
        return f"Same rank as {runner_up.doc_id}, but published later."
    return "The sources rank equally, so neither figure is confirmed."


def resolve_conflict(
    metric: str,
    period: str,
    facts: list[ExtractedFact],
    triage_by_id: dict[str, TriageResult],
    adjusted: dict[str, ExtractedFact] | None = None,
) -> ConflictRecord:
    """Resolve a conflict: corrected figures first, then source authority and recency.

    `adjusted` holds the facts that turned out to be the adjusted measure.
    """
    adjusted = adjusted or {}
    superseded = _superseded_facts(facts, triage_by_id)
    current = [f for f in facts if f.fact_id not in superseded and f.fact_id not in adjusted]
    unclear = _unclear_sources(current)

    def preference(f: ExtractedFact) -> tuple:
        stale_first, authority, *rest = _preference_key(f, triage_by_id)
        return (stale_first, authority, f.source_id in unclear, *rest)

    ranked = sorted(current, key=preference)
    old = ", ".join(
        sorted({f"{_show(f)} ({f.source_id})" for f in facts if f.fact_id in superseded})
    )
    if not ranked:
        return ConflictRecord(
            metric=metric,
            period=period,
            facts=facts,
            preferred_fact_id="",
            resolution=(
                f"Every figure here was later corrected or restated ({old}), and the "
                "corrected figure was not found. Do not use any of them as current."
            ),
        )

    preferred = ranked[0]
    pref_triage = triage_by_id[preferred.source_id]
    loser = next((f for f in ranked if not _same_value(f, preferred)), None)
    reasons = []
    relabelled = [f for f in facts if f.fact_id in adjusted and f.fact_id not in superseded]
    for f in relabelled:
        label = adjusted[f.fact_id]
        reasons.append(
            f"{_show(f)} from {f.source_id} is the adjusted figure ({label.source_id} gives "
            f"{_show(label)} as {label.metric.replace('_', ' ')}), which is a different measure."
        )
    if superseded:
        reasons.append(f"Corrected/restated figure; superseded values: {old}.")
    if loser and preferred.source_id in unclear:
        reasons.append(
            f"{preferred.source_id} gives more than one figure, perhaps for parts of the "
            "company, so none of them is confirmed as the total."
        )
    elif loser:
        other = triage_by_id[loser.source_id]
        if loser.source_id in unclear and _authority(other) == _authority(pref_triage):
            reasons.append(
                f"{loser.source_id} gives more than one figure, perhaps for parts of the company."
            )
        else:
            reasons.append(_reason(pref_triage, other))
    return ConflictRecord(
        metric=metric,
        period=period,
        facts=facts,
        preferred_fact_id=preferred.fact_id,
        resolution=f"Preferred {_show(preferred)} from {preferred.source_id}. {' '.join(reasons)}",
        different_measures=bool(relabelled) and not loser and not superseded,
    )


# --- arithmetic checks -----------------------------------------------------------------


def own_calculation(
    fact_id: str, metric: str, value: str, period: str, statement: str, inputs: list[ExtractedFact]
) -> ExtractedFact:
    return ExtractedFact(
        fact_id=fact_id,
        source_id=",".join(dict.fromkeys(f.source_id for f in inputs)),
        metric=metric,
        value=value,
        unit="%",
        period=period,
        fact_type=FactType.OWN_CALCULATION,
        statement=statement,
        quote="",
    )


def _distinct(facts: list[ExtractedFact]) -> list[ExtractedFact]:
    """Drop facts that repeat an earlier fact's value."""
    out: list[ExtractedFact] = []
    for f in facts:
        if not any(_same_value(f, kept) for kept in out):
            out.append(f)
    return out


def _check_margins(
    find, periods: list[str], rejected: set[str]
) -> list[tuple[ExtractedFact, ExtractedFact]]:
    """EBITDA / revenue against the reported margin. Returns (calculation, revenue) pairs.

    Every revenue figure is tried, including one that lost a conflict: a figure that
    does not fit the reported margin is evidence against it.
    """
    out = []
    for period in periods:
        ebitda = next(iter(find("ebitda", "inr", period)), None)
        reported = next(iter(find("ebitda_margin", "pct", period)), None)
        if not ebitda:
            continue
        for rev in _distinct(find("revenue", "inr", period, include_rejected=True)):
            e, r = _quantity(ebitda), _quantity(rev)
            if not e.value or not r.value or r.value <= r.tolerance:
                continue
            margin = e.value / r.value * 100
            note = ""
            inputs = [ebitda, rev]
            if reported:
                inputs.append(reported)
                # The range the margin could lie in, given how the inputs were rounded.
                corners = [
                    (e.value + de) / (r.value + dr) * 100
                    for de in (-e.tolerance, e.tolerance)
                    for dr in (-r.tolerance, r.tolerance)
                ]
                m = _quantity(reported)
                fits = (
                    min(corners) - m.tolerance - 0.05
                    <= m.value
                    <= max(corners) + m.tolerance + 0.05
                )
                verb = "matches" if fits else "does not match"
                note = f", which {verb} the reported {_show(reported)}"
            label = " (the figure not preferred)" if rev.fact_id in rejected else ""
            calc = own_calculation(
                f"CALC_margin_{ebitda.fact_id}_{rev.fact_id}",
                "ebitda_margin_check",
                f"{margin:.1f}%",
                ebitda.period,
                f"EBITDA {_show(ebitda)} / revenue {_show(rev)}{label} = {margin:.1f}%{note}",
                inputs,
            )
            out.append((calc, rev))
    return out


def _check_order_book(find, periods: list[str]) -> list[ExtractedFact]:
    """Growth of the latest order book over the one exactly a year earlier."""
    pairs = []
    for period in periods:
        earlier = year_earlier(period)
        new = next(iter(find("order_book", "inr", period)), None)
        old = next(iter(find("order_book", "inr", earlier)), None) if earlier else None
        if new and old and (_quantity(old).value or 0) > 0:
            pairs.append((period, new, old))
    if not pairs:
        return []
    _, new, old = max(pairs, key=lambda p: (recency(p[0])[1:], p[0]))
    growth = (_quantity(new).value / _quantity(old).value - 1) * 100
    return [
        own_calculation(
            "CALC_ob_growth",
            "order_book_growth_yoy",
            f"{growth:.1f}%",
            new.period,
            f"Order book growth: {_show(new)} / {_show(old)} - 1 = {growth:.1f}%",
            [new, old],
        )
    ]


_DEMAND_WORDS = ("gst", "tax_demand", "penalty", "contingent_liability")


def _check_demands(facts: list[ExtractedFact], find, periods: list[str]) -> list[ExtractedFact]:
    """Each tax or legal demand as a share of the latest profit, to show its scale."""
    demands = _distinct(
        [
            f
            for f in facts
            if any(k in f.metric.lower().replace(" ", "_") for k in _DEMAND_WORDS)
            and _quantity(f).kind == "inr"
            and (_quantity(f).value or 0) > 0
        ]
    )
    profits = [
        (recency(p), fact)
        for p in periods
        if recency(p)[0] and (fact := next(iter(find("profit_after_tax", "inr", p)), None))
    ]
    if not demands or not profits:
        return []
    profit = max(profits, key=lambda p: p[0])[1]
    profit_value = _quantity(profit).value
    if profit_value <= 0:
        return []
    out = []
    for demand in demands:
        ratio = _quantity(demand).value / profit_value * 100
        name = demand.metric.replace("_", " ")
        out.append(
            own_calculation(
                f"CALC_demand_pat_ratio_{demand.fact_id}",
                f"{demand.metric}_to_pat_ratio",
                f"{ratio:.1f}%",
                demand.period,
                f"{name}: {_show(demand)} is {ratio:.1f}% of {profit.period or 'reported'} "
                f"profit after tax ({_show(profit)})",
                [demand, profit],
            )
        )
    return out


def _run_checks(
    facts: list[ExtractedFact],
    published: dict[str, date] | None,
    rejected: set[str],
) -> tuple[list[ExtractedFact], list[tuple[ExtractedFact, ExtractedFact]]]:
    usable = [
        f
        for f in facts
        if f.status != FactStatus.SUPERSEDED and f.fact_type != FactType.PROMOTIONAL_CLAIM
    ]
    groups = {
        key: [f for f in group if _quantity(f).value is not None]
        for key, group in group_facts_by_metric(usable, published).items()
    }
    periods = list(dict.fromkeys(period for _, period, _ in groups))

    def find(metric: str, kind: str, period: str, include_rejected: bool = False):
        found = groups.get((metric, period, kind), [])
        return [f for f in found if include_rejected or f.fact_id not in rejected]

    margins = _check_margins(find, periods, rejected)
    accepted = [f for f in usable if f.fact_id not in rejected]
    calcs = [calc for calc, _ in margins]
    calcs += _check_order_book(find, periods)
    calcs += _check_demands(accepted, find, periods)
    return calcs, margins


def run_arithmetic_checks(
    facts: list[ExtractedFact],
    published: dict[str, date] | None = None,
    rejected: set[str] | None = None,
) -> list[ExtractedFact]:
    """Cross-check figures using arithmetic: margin consistency, growth, tax demands.

    `facts` should be in order of preference: where several facts give the same measure
    and period, the first is used. `rejected` holds the IDs of facts that lost a
    conflict; only a rejected revenue figure is still tried, to show whether it fits.
    """
    return _run_checks(facts, published, rejected or set())[0]


# --- the stage itself ------------------------------------------------------------------


def reconcile(
    facts: list[ExtractedFact],
    triage_results: list[TriageResult],
) -> tuple[list[VerifiedFact], list[ConflictRecord], list[ExtractedFact]]:
    """Reconcile all facts: detect conflicts, resolve them, run arithmetic checks."""
    triage_by_id = {t.doc_id: t for t in triage_results}
    published = {t.doc_id: t.published for t in triage_results if t.published}
    groups = group_facts_by_metric(facts, published)

    corrected: set[str] = set()
    historical: set[str] = set()
    for (metric, _period, _kind), group in groups.items():
        corrected |= _superseded_facts(group, triage_by_id)
        if is_state_metric(metric):
            historical |= {f.fact_id for f in group if triage_by_id[f.source_id].is_stale}

    adjusted = _unlabelled_adjusted(groups, triage_by_id)
    conflicts: list[ConflictRecord] = []
    replaced_by: dict[str, str] = {}
    for metric, period, group in detect_conflicts(groups):
        record = resolve_conflict(metric, period, group, triage_by_id, adjusted)
        conflicts.append(record)
        winner = next((f for f in group if f.fact_id == record.preferred_fact_id), None)
        for f in group:
            if f.fact_id in adjusted and f.fact_id not in corrected:
                continue
            if winner and (f.fact_id in corrected or not _same_value(f, winner)):
                replaced_by[f.fact_id] = winner.fact_id

    for f in facts:
        if f.fact_id in corrected and f.fact_id not in replaced_by:
            if new := _named_replacement(f, facts, published):
                replaced_by[f.fact_id] = new.fact_id

    verified = [
        VerifiedFact(
            fact=f,
            preferred=f.fact_id not in corrected | historical | adjusted.keys()
            and f.fact_id not in replaced_by,
            superseded_by=replaced_by.get(f.fact_id),
            is_historical=f.fact_id in historical,
            is_unlabelled_adjusted=f.fact_id in adjusted and f.fact_id not in corrected,
        )
        for f in facts
    ]

    ordered = sorted(
        (f for f in facts if f.fact_id not in corrected | historical),
        key=lambda f: _preference_key(f, triage_by_id),
    )
    own_calcs, margins = _run_checks(ordered, published, set(replaced_by) | adjusted.keys())
    for record in conflicts:
        ids = {f.fact_id for f in record.facts}
        evidence = [calc.statement for calc, rev in margins if rev.fact_id in ids]
        if evidence:
            record.resolution += f" Cross-check: {'; '.join(evidence)}."

    logger.info(
        "Reconciled: %d facts, %d conflicts, %d own calculations",
        len(verified),
        len(conflicts),
        len(own_calcs),
    )
    return verified, conflicts, own_calcs
