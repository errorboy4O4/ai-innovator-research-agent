"""Decide when two extracted metrics measure the same thing.

The extraction model names metrics freely ("net_profit", "profit_after_tax"). Names for
the same measure share a key; growth, guidance, exports, standalone accounts and so on
get their own keys, so unlike figures are never reported as a conflict.
"""

from __future__ import annotations

import re

from .figures import Quantity, quantity
from .models import ExtractedFact, FactType

_DOWN = {"contraction", "decline", "decrease", "fall", "drop", "deterioration", "reduction"}
_UP = {"growth", "expansion", "increase", "rise", "improvement"}
_CHANGE_WORDS = _DOWN | _UP | {"yoy", "qoq", "change", "cagr"}
_MONEY_METRICS = {"revenue", "ebitda", "profit_after_tax", "order_book"}

_DOWN_TEXT = re.compile(
    r"\b(fell|falls?|fallen|down|declin\w+|decreas\w+|drop\w*|contract(ed|ion)|shrank|lower|reduced)\b"
)
_UP_TEXT = re.compile(
    r"\b(rose|rises?|risen|up|grew|grow\w*|increas\w+|improv\w+|expan\w+|higher)\b"
)
_QOQ_TEXT = re.compile(r"\bqoq\b|\bq-o-q\b|quarter[- ]on[- ]quarter|\bsequential")
_YOY_TEXT = re.compile(r"\byoy\b|\by-o-y\b|year[- ](on|over)[- ]year|year[- ]ago|last year")
_GUIDANCE_TEXT = re.compile(
    r"\b(guidance|guided|expects?|expected to|targets?|targeting|aims?|outlook|forecasts?"
    r"|aspir\w+)\b"
)

# Qualifiers that make a figure a different measure from the plain metric.
_QUALIFIERS = [
    ("previous_year", re.compile(r"(previous|prior|last)_year|year_ago")),
    ("export", re.compile(r"exports?(_|$)|overseas|international")),
    ("domestic", re.compile(r"domestic")),
    ("segment", re.compile(r"segment|division|subsidiary")),
    ("customer", re.compile(r"customer|client")),
    ("cost", re.compile(r"(^|_)(costs?|expenses?|cogs)(_|$)")),
    ("adjusted", re.compile(r"adjusted|excluding|(^|_)ex_|before_(exceptional|one)|underlying")),
    ("store", re.compile(r"same_store|like_for_like")),
    ("volume", re.compile(r"volume|tonnage")),
    ("other_income", re.compile(r"including_other_income")),
]

# Figures that describe the company as it is now, so an old one must not pass as current.
_STATE_RE = re.compile(
    r"capacity|utili[sz]ation|(net|gross|total|long_term|short_term)_debt|borrowing|pledge"
    r"|holding|ownership|share_price|market_cap|market_share|production_share|receivable"
    r"|rating|headcount|employees"
)


def is_state_metric(metric: str) -> bool:
    return bool(_STATE_RE.search(metric)) and "_change" not in metric


def _base_metric(m: str) -> str:
    words = set(m.split("_"))
    if "pledge" in m:
        return "promoter_pledge"
    if words & {"share", "shares", "portion", "mix", "per"}:
        return m
    if "margin" in m:
        if "gross" in m:
            return "gross_margin"
        if "net" in words or "pat" in words:
            return "net_margin"
        if "ebit" in words or "pbt" in words:
            return "ebit_margin"
        return "ebitda_margin"
    if "ebitda" in m:
        return "ebitda"
    if any(k in m for k in ("order_book", "order_backlog", "orderbook")):
        return "order_book"
    if "receivable" in m and "day" in m:
        return "receivable_days"
    if any(k in m for k in ("profit_after_tax", "net_profit")) or "pat" in words:
        return "profit_after_tax"
    if words & {"revenue", "revenues", "sales", "topline", "turnover"}:
        return "revenue"
    return m


def _is_standalone(fact: ExtractedFact) -> bool:
    text = f"{fact.metric} {fact.period} {fact.statement} {fact.quote}".lower()
    return "standalone" in text and "consolidated" not in text


def _is_guidance(fact: ExtractedFact) -> bool:
    if re.search(r"guidance|target|outlook|forecast|expected", fact.metric.lower()):
        return True
    return fact.fact_type == FactType.MANAGEMENT_CLAIM and bool(
        _GUIDANCE_TEXT.search(fact.statement.lower())
    )


def metric_key(fact: ExtractedFact) -> str:
    """Canonical metric name: qualifiers, base measure, and "_change" for growth and moves."""
    kind = quantity(fact.value, fact.unit).kind
    m = re.sub(r"[\s-]+", "_", fact.metric.strip().lower())
    m = re.sub(r"_?consolidated_?", "_", m).strip("_")
    words = set(m.split("_"))
    base = _base_metric(m)
    context = f"{fact.unit} {fact.value} {fact.statement}".lower()

    prefix = ""
    if base != m or base in _MONEY_METRICS:
        prefix = "".join(f"{name}_" for name, pattern in _QUALIFIERS if pattern.search(m))
    if _is_standalone(fact) and "standalone" not in base:
        prefix = f"standalone_{prefix}"
    if _is_guidance(fact):
        prefix = f"guidance_{prefix}"

    suffix = ""
    if words & _CHANGE_WORDS or kind == "pp":
        suffix = "_change"
    elif kind == "pct" and base in _MONEY_METRICS:
        # "Revenue 12%" is growth only if something says so; otherwise it is a share.
        moved = _UP_TEXT.search(context) or _DOWN_TEXT.search(context)
        suffix = "_change" if moved or _YOY_TEXT.search(context) else "_percentage"
    if suffix == "_change":
        if "cagr" in words or "cagr" in context:
            suffix = "_change_cagr"
        elif "qoq" in words or ("yoy" not in words and _QOQ_TEXT.search(context)):
            if not _YOY_TEXT.search(context) or "qoq" in words:
                suffix = "_change_qoq"
        base = re.sub(r"_change$", "", base)
    return f"{prefix}{base}{suffix}"


def signed_quantity(fact: ExtractedFact) -> tuple[Quantity, bool]:
    """The fact's quantity with the direction of a change applied, and whether it is known.

    "Contraction of 120 bps" and "-120 bps" are the same move; "+12%" and "-12%" are not.
    """
    q = quantity(fact.value, fact.unit)
    if q.value is None:
        return q, False
    words = set(re.split(r"[\s_-]+", fact.metric.lower()))
    text = fact.statement.lower()
    down, up = bool(_DOWN_TEXT.search(text)), bool(_UP_TEXT.search(text))
    if q.value < 0:
        negative = True
    elif "+" in fact.value:
        negative = False
    elif words & _DOWN:
        negative = True
    elif down != up:
        negative = down
    elif words & _UP:
        negative = False
    else:
        return q, False
    return Quantity(q.kind, -abs(q.value) if negative else abs(q.value), q.tolerance), True
