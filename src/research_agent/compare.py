"""Find facts that mean more when they are read together.

Growth can come from one gain, a target can need an unlikely second half, and a claim can
clash with a figure in another document. Code does the sums. A model then picks the facts
that belong together, and code keeps only the points that those facts support.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import date

from .config import FORBIDDEN_AS_EVIDENCE, FORBIDDEN_PHRASES, PROMPTS_DIR, TEMPERATURE
from .figures import Figure, display, figures_in
from .llm import LLMError, call_llm_json
from .materiality import COMMON_WORDS, MaterialCategory, categorise
from .metrics import fact_quantity, metric_key
from .models import ExtractedFact, FactType, Point, VerifiedFact
from .periods import canonical_period, year_earlier
from .reconcile import own_calculation
from .sanitize import one_line
from .verify import is_plain_count, known_quantities, states

logger = logging.getLogger(__name__)

MAX_POINTS = 5
MAX_POINT_CHARS = 300  # the longest text the writer is shown

Found = dict[tuple[str, str, str], ExtractedFact]


def _show(fact: ExtractedFact) -> str:
    return display(fact.value, fact.unit)


def _crore(value: float) -> str:
    return f"₹{value:,.1f}".removesuffix(".0") + " crore"


def _moved(percent: float) -> str:
    return f"{'fell' if percent < 0 else 'rose'} {abs(percent):.1f}%"


def _signed(percent: float) -> str:
    return f"{percent:+.1f}%"


# --- sums done by code -----------------------------------------------------------------

_NO_GROWTH_RATE = {"pct", "pp", "none", "inr per share"}


def _year_changes(found: Found) -> list[ExtractedFact]:
    """Changes from a year earlier that no source reports."""
    out = []
    for (metric, period, kind), new in found.items():
        old = found.get((metric, year_earlier(period) or "", kind))
        skip = new.entity or kind in _NO_GROWTH_RATE or re.search(r"guidance|_change", metric)
        if skip or not old or (f"{metric}_change", period, "pct") in found:
            continue
        now, before = fact_quantity(new).value, fact_quantity(old).value
        if now <= 0 or before <= 0 or now == before:
            continue
        change = (now / before - 1) * 100
        out.append(
            own_calculation(
                f"CALC_change_{new.fact_id}",
                f"{metric}_change_over_the_year",
                _signed(change),
                new.period,
                f"{new.metric.replace('_', ' ')}: {_show(new)} ({new.period}) against "
                f"{_show(old)} ({old.period}), so it {_moved(change)}",
                [new, old],
            )
        )
    return out


def _target_needs(found: Found) -> list[ExtractedFact]:
    """The growth that a full-year target needs from the rest of the year."""
    out = []
    for (metric, year, kind), target in found.items():
        if not metric.startswith("guidance_") or kind != "inr" or not year.startswith("fy"):
            continue
        name, last_year = metric.removeprefix("guidance_"), year_earlier(year)
        full = found.get((name, last_year, kind))
        for span in ("9m", "h1", "q1"):
            done = found.get((name, f"{span} {year}", kind))
            before = found.get((name, f"{span} {last_year}", kind))
            if not (full and done and before):
                continue
            left = fact_quantity(target).value - fact_quantity(done).value
            base = fact_quantity(full).value - fact_quantity(before).value
            if left > 0 and base > 0:
                growth = (left / base - 1) * 100
                out.append(
                    own_calculation(
                        f"CALC_needs_{target.fact_id}",
                        f"{name}_target_needs",
                        f"{growth:.1f}%",
                        target.period,
                        f"To reach the {name.replace('_', ' ')} target of {_show(target)} for "
                        f"{target.period}, the rest of the year must bring {_crore(left)}, a "
                        f"change of {_signed(growth)} from {_crore(base)} in the same part of "
                        f"the year before",
                        [target, done, full, before],
                    )
                )
            break
    return out


# Which result an item is part of, in the words used for it. The first match counts.
_BASES = [
    ("profit_after_tax", re.compile(r"net of tax|after[- ]tax|post[- ]tax")),
    (
        "ebitda",
        re.compile(
            r"cost of (?:goods|materials|sales)|inventor|stock gain|\bebitda\b"
            r"|operating (?:cost|profit)"
        ),
    ),
    ("profit_before_tax", re.compile(r"pre-?\s?tax|before tax|exceptional")),
]
_GAIN_RE = re.compile(
    r"\bgains?\b|profit (?:on|from)|credit|receipt|refund"
    r"|(?:other|one-off|one-time|exceptional) income"
)
_CHARGE_RE = re.compile(r"\bloss(?:es)?\b|charge|impairment|write-?off|provision|expense|penalt")
_REVERSAL_RE = re.compile(r"write-?back|written back|reversal")


def _direction(text: str) -> int:
    """1 for a gain, -1 for a charge, 0 if the words do not settle it."""
    if _REVERSAL_RE.search(text):
        return 1
    return bool(_GAIN_RE.search(text)) - bool(_CHARGE_RE.search(text))


_NET_AMOUNT_RE = re.compile(r"₹\s?[\d,.]+ (?:crore|lakh),? (?=net of tax|after[- ]tax|post[- ]tax)")


def _amount(fact: ExtractedFact, text: str, basis: str) -> float | None:
    """The item in crore. Where a text gives it before and after tax, "₹20 crore (₹16 crore
    net of tax)", the second belongs to profit after tax."""
    amounts = [f for f in figures_in(text) if f.quantity.kind == "inr" and f.quantity.value]
    if basis == "profit_after_tax" and len(amounts) > 1:
        net = _NET_AMOUNT_RE.search(text)
        amounts = figures_in(net.group()) if net else []
        return abs(amounts[0].quantity.value) if amounts else None
    return abs(fact_quantity(fact).value)


def _one_off_effect(fact: ExtractedFact) -> tuple[str, float] | None:
    """(the result an item is part of, its effect in crore), if the words say both."""
    if fact.entity or categorise(fact) != MaterialCategory.ONE_OFF_ITEM:
        return None
    quantity = fact_quantity(fact)
    if quantity.kind != "inr" or not quantity.value:
        return None
    for text in (fact.statement.lower(), fact.quote.lower()):
        basis = next((name for name, pattern in _BASES if pattern.search(text)), None)
        if basis:
            amount, sign = _amount(fact, text, basis), _direction(text)
            return (basis, sign * amount) if sign and amount else None
    return None


def _without_one_offs(found: Found) -> list[ExtractedFact]:
    """Each result against a year earlier with one-off gains and losses taken out."""
    effects: dict[tuple[str, str], list[tuple[float, ExtractedFact]]] = defaultdict(list)
    for (_, period, _), fact in found.items():
        effect = _one_off_effect(fact)
        if effect and all(abs(effect[1] - seen) > 0.05 for seen, _ in effects[effect[0], period]):
            effects[effect[0], period].append((effect[1], fact))

    out = []
    for (basis, period), items in list(effects.items()):
        earlier = year_earlier(period) or ""
        new, old = (found.get((basis, p, "inr")) for p in (period, earlier))
        if not new or not old or not items:
            continue
        before_items = effects.get((basis, earlier), [])
        gains = [sum(amount for amount, _ in group) for group in (items, before_items)]
        now, before = (fact_quantity(f).value - g for f, g in zip((new, old), gains))
        if now <= 0 or before <= 0:
            continue
        change = (now / before - 1) * 100
        name = basis.replace("_", " ").replace("ebitda", "EBITDA")
        amounts = ", ".join(_crore(abs(amount)) for amount, _ in items)
        last = f"{_crore(before)} in {old.period}"
        if not before_items:
            last += " (no such item was found for that period)"
        out.append(
            own_calculation(
                f"CALC_without_{new.fact_id}",
                f"{basis}_without_one_offs",
                _signed(change),
                new.period,
                f"{name} was {_show(new)}; without one-off items ({amounts}) it was "
                f"{_crore(now)} in {new.period} against {last}, so it {_moved(change)}",
                [new, old, *(f for _, f in items + before_items)],
            )
        )
    return out


def run_comparisons(facts: list[ExtractedFact], published: dict[str, date]) -> list[ExtractedFact]:
    """Sums that put a figure in context. `facts` are the preferred ones, best source first."""
    found: Found = {}
    for fact in facts:
        quantity = fact_quantity(fact)
        if fact.fact_type == FactType.PROMOTIONAL_CLAIM or quantity.value is None:
            continue
        period = canonical_period(fact.period, published.get(fact.source_id))
        found.setdefault((metric_key(fact), period, quantity.kind), fact)
    return _without_one_offs(found) + _target_needs(found) + _year_changes(found)


# --- facts that belong together --------------------------------------------------------


def _line(fact: ExtractedFact) -> str:
    about = f" of {one_line(fact.entity)}" if fact.entity else ""
    period = f" ({one_line(fact.period)})" if fact.period else ""
    said = one_line(fact.statement)[:300]
    return (
        f"- {fact.fact_id} [{fact.source_id.replace(',', ', ')}] {one_line(fact.metric)}{about}: "
        f"{one_line(_show(fact))}{period} -- {said} [{fact.fact_type.value}]"
    )


def _gives(fact: ExtractedFact, figure: Figure) -> bool:
    quantities = known_quantities(fact) + [g.quantity for g in figures_in(fact.statement)]
    return any(states(figure, q) for q in quantities)


def _shared_words(fact: ExtractedFact, text: str) -> int:
    def words(s: str) -> set[str]:
        return set(re.findall(r"[a-z]{3,}", s.lower())) - COMMON_WORDS

    return len(words(text) & words(f"{fact.metric.replace('_', ' ')} {fact.statement}"))


def _check(entry: object, by_id: dict[str, ExtractedFact]) -> Point | str:
    """The point, or why it cannot be used."""
    if not isinstance(entry, dict) or not isinstance(entry.get("facts"), list):
        return "not in the expected format"
    text = one_line(str(entry.get("point") or "")).strip()
    ids = list(dict.fromkeys(str(i).strip().strip("[]") for i in entry["facts"]))
    if not text or len(text) > MAX_POINT_CHARS:
        return "no text, or too much of it"
    if unknown := [i for i in ids if i not in by_id]:
        return f"unknown fact {unknown[0]}"
    if len(ids) < 2:
        return "needs at least two facts"
    for label, pattern in FORBIDDEN_PHRASES + FORBIDDEN_AS_EVIDENCE:
        if re.search(rf"\b(?:{pattern})", text.lower()):
            return f"contains '{label}'"
    facts = [by_id[i] for i in ids]
    for figure in figures_in(text):
        if is_plain_count(figure) or any(_gives(f, figure) for f in facts):
            continue
        # The model may use a fact without naming it. Accept one on the same subject.
        others = [f for f in by_id.values() if _gives(f, figure)]
        best = max(others, key=lambda f: _shared_words(f, text), default=None)
        if best is None or _shared_words(best, text) < 2:
            return f"{figure.text} is not in the facts it names"
        facts.append(best)
    sources = dict.fromkeys(s for f in facts for s in f.source_id.split(","))
    return Point(
        text=text,
        fact_ids=[f.fact_id for f in facts],
        source_ids=list(sources),
        is_risk=str(entry.get("side") or "").strip().lower() == "risk",
    )


def find_points(facts: list[VerifiedFact], calcs: list[ExtractedFact]) -> list[Point]:
    """Ask the model which facts change the picture together. A failure here only means
    a plainer brief, so it does not stop the run."""
    usable = [
        vf.fact for vf in facts if vf.preferred and vf.fact.fact_type != FactType.PROMOTIONAL_CLAIM
    ] + calcs
    by_id = {f.fact_id: f for f in usable}
    prompt = (PROMPTS_DIR / "compare.md").read_text(encoding="utf-8")
    payload = "<source_data>\n" + "\n".join(_line(f) for f in usable) + "\n</source_data>"
    try:
        reply = call_llm_json(prompt, payload, temperature=TEMPERATURE["compare"])
    except LLMError as e:
        logger.warning("The comparison step did not run: %s", e)
        return []
    if isinstance(reply, list) and len(reply) == 1:
        reply = reply[0]
    entries = reply.get("points") if isinstance(reply, dict) else reply
    points = []
    for entry in entries if isinstance(entries, list) else []:
        point = _check(entry, by_id)
        if isinstance(point, str):
            logger.warning("Dropped a comparison (%s): %r", point, entry)
        else:
            points.append(point)
    logger.info("Found %d sets of facts to read together", len(points))
    return points[:MAX_POINTS]
