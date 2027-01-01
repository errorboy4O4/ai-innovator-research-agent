"""Decide when two extracted metrics measure the same thing.

The extraction model names metrics freely ("net_profit", "profit_after_tax"). Names for
the same measure share a key; growth, guidance, exports, standalone accounts and so on
get their own keys, so unlike figures are never reported as a conflict.
"""

from __future__ import annotations

import re

from .figures import Quantity, parse_numeric, quantity
from .models import ExtractedFact, FactType

_DOWN = {"contraction", "decline", "decrease", "fall", "drop", "deterioration", "reduction"}
_UP = {"growth", "expansion", "increase", "rise", "improvement"}
_CHANGE_WORDS = _DOWN | _UP | {"yoy", "qoq", "change", "cagr"}
_MONEY_METRICS = {"revenue", "ebitda", "profit_after_tax", "order_book"}

_DOWN_TEXT = re.compile(
    r"\b(fell|falls?|fallen|down|declin\w+|decreas\w+|drop\w*|contract(ed|ion)|shrank|lower|reduced|worse\w*)\b"
)
_UP_TEXT = re.compile(
    r"\b(rose|rises?|risen|up|grew|grow\w*|increas\w+|improv\w+|expan\w+|higher|better)\b"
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
    r"capacity|utili[sz]ation|(^|_)debt(_|$)|borrowing|pledge"
    r"|holding|ownership|share_price|market_cap|market_share|production_share|receivable"
    r"|(^|_)ratings?(_|$)|headcount|(^|_)employees"
)


def is_state_metric(metric: str) -> bool:
    return bool(_STATE_RE.search(metric)) and "_change" not in metric


# Words that do not change what is measured.
_NEUTRAL_RE = re.compile(
    r"from|operations?|total|net|overall|reported|company|group|after|tax|the|of|in|for|and|as|at"
    r"|quarter(ly)?|annual|yearly|year|half|nine|months?|period|current|latest|end(ed|ing)?|ttm"
    r"|q[1-4]|h[12]|9m|(fy)?\d+|guidance|target|outlook|forecast|expected|on|over|percentage|percent"
    r"|pct|value|amount|rate|day|days|figure"
)
_MEASURES = [
    ("gross_margin", re.compile(r"gross_(profit_)?margins?")),
    ("net_margin", re.compile(r"(net|pat)_(profit_)?margins?|profit_after_tax_margins?")),
    ("ebit_margin", re.compile(r"(ebit|pbt)_margins?")),
    ("ebitda_margin", re.compile(r"ebitda_margins?|margins?_ebitda")),
    ("ebitda", re.compile(r"(operating_)?ebitda")),
    ("order_book", re.compile(r"order_?book|order_backlog")),
    ("receivable_days", re.compile(r"receivables?_days?|days?_receivables?")),
    ("profit_after_tax", re.compile(r"profits?_after_tax|net_profits?|pat")),
    ("revenue", re.compile(r"(operating_)?revenues?|sales|topline|turnover")),
]


def _base_metric(m: str) -> str:
    """The standard measure a name stands for, or the name itself.

    A name is shortened only when every other word in it is neutral or a known qualifier.
    "Cement revenue", "net interest margin" and "debt to EBITDA" keep their own names.
    """
    if "pledge" in m:
        return "promoter_pledge"
    if {"share", "shares", "portion", "mix", "per"} & set(m.split("_")):
        return m
    for name, pattern in _MEASURES:
        match = re.search(rf"(?:^|_)(?:{pattern.pattern})(?=_|$)", m)
        if not match:
            continue
        rest = f"{m[: match.start()]}_{m[match.end() :]}"
        rest = re.sub(r"(adjusted|excluding|including|before|underlying|(?<![a-z])ex)_.*", "", rest)
        for _, qualifier in _QUALIFIERS:
            rest = qualifier.sub("_", rest)
        left = [w for w in rest.split("_") if w and w not in _CHANGE_WORDS]
        return name if all(_NEUTRAL_RE.fullmatch(w) for w in left) else m
    return m


def is_measure_name(text: str) -> bool:
    """Whether a label such as "Net sales" or "PAT" only names a measure."""
    name = re.sub(r"\W+", "_", text.strip().lower()).strip("_")
    left = [w for w in name.split("_") if not _NEUTRAL_RE.fullmatch(w)]
    return not left or _base_metric(name) in {measure for measure, _ in _MEASURES}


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
    kind = fact_quantity(fact).kind
    m = re.sub(r"[\s-]+", "_", fact.metric.strip().lower())
    m = re.sub(r"_?consolidated_?", "_", m).strip("_")
    owner = re.sub(r"\W+", "_", fact.entity.lower()).strip("_")
    if owner:
        # "orvane_revenue" and "revenue", both of Orvane Fabrics, are one metric.
        m = re.sub(rf"(^|_)(?:{owner}|{owner.partition('_')[0]})(?=_|$)", "", m).strip("_") or m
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
    return f"{owner}_{prefix}{base}{suffix}" if owner else f"{prefix}{base}{suffix}"


_CLAUSE_RE = re.compile(
    r"[,;]\s|\b(?:due to|because|helped by|driven by|led by|despite|while|owing to|thanks to"
    r"|on account of|as(?! (?:of|at|on|per)\b))\b"
)


def _direction_text(fact: ExtractedFact) -> str:
    """The part of the statement about the figure itself, not about its cause."""
    text = fact.statement.lower()
    number = re.search(r"\d[\d,]*(?:\.\d+)?", fact.value)
    for clause in _CLAUSE_RE.split(text):
        if number and re.search(rf"(?<![\d.]){re.escape(number.group())}(?![\d.])", clause):
            return clause
    return text


_DENIAL_RE = re.compile(
    r"\b(?:do(?:es)?|did|has|have|had) not (?:\w+ ){0,3}?"
    r"(?:hold|held|own|owned|have|received?|earn|earned|pay|paid)\b[^.;,]{0,40}\d"
)


def is_denial(fact: ExtractedFact) -> bool:
    """Whether the figure stands in a denial: "We do not hold 2% or more of the shares"."""
    return any(_DENIAL_RE.search(text.lower()) for text in (fact.statement, fact.quote))


def fact_quantity(fact: ExtractedFact) -> Quantity:
    """The fact's quantity. Earnings per share in plain rupees is per share, not money."""
    q = quantity(fact.value, fact.unit)
    name = re.sub(r"[\s-]+", "_", fact.metric.lower())
    per_share = re.search(r"(^|_)(eps|(earnings|dividend)_per_share)(_|$)", name)
    if per_share and q.kind in ("inr", "per share", "none"):
        value = parse_numeric(fact.value)
        scale = abs(q.value / value) if value and q.value else 1.0
        return Quantity("inr per share", value, q.tolerance / scale)
    return q


def signed_quantity(fact: ExtractedFact) -> tuple[Quantity, bool]:
    """The fact's quantity with the direction of a change applied, and whether it is known.

    "Contraction of 120 bps" and "-120 bps" are the same move; "+12%" and "-12%" are not.
    """
    q = fact_quantity(fact)
    if q.value is None:
        return q, False
    words = set(re.split(r"[\s_-]+", fact.metric.lower()))
    text = _direction_text(fact)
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
