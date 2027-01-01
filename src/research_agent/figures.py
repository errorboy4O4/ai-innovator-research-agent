"""Read figures out of text: numbers, signs, units and scales, in one comparable form."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

NUMBER = r"\d[\d,]*(?:\.\d+)?"
_DASHES = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_DASH_CLASS = re.escape(_DASHES)
# A sign counts only at the start or after a space, bracket or currency mark, so the
# dash in a range such as "15-17" is not read as a minus.
_NUMBER_RE = re.compile(
    rf"(?:(?<![^\s(\u20b9$|])(?P<sign>[+{_DASH_CLASS}])\s?(?:\u20b9|rs\.?|inr)?\s?)?(?P<num>{NUMBER})",
    re.IGNORECASE,
)
_ACCOUNTING_NEGATIVE_RE = re.compile(
    rf"^\W*\(\s*(?:\u20b9|rs\.?)?\s*({NUMBER})\s*%?\s*\)", re.IGNORECASE
)

MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december"
    "|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec"
)
_UNIT_AFTER = (
    r"\s*(?:%|per\s?cent|bps|basis|percentage|lakh|lac|crore|cr\b|million|mn\b|billion|bn\b"
    r"|days|times|x\b|tonnes|shares|mw\b)"
)
# Dates, periods and source tags contain digits but are not figures.
_NOT_FIGURES = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\[[^\[\]]*\bS\d+[^\[\]]*\]",
        r"\bS\d+\b",
        r"\b(?:ind as|ifrs|iso|sections?|rule|regulation|nifty|sensex|bse|nse)\s+\d+\b(?![.,]\d)",
        r"\b20\d\d-\d{1,2}-\d{1,2}\b",
        r"\b\d{1,2}/\d{1,2}/20\d\d\b",
        rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\b(?:,?\s+'?\d{{2,4}}\b)?",
        rf"\b(?:{MONTHS})\s+\d{{1,2}}(?:st|nd|rd|th)?,\s+20\d\d\b",
        rf"\b(?:{MONTHS})[\s'-]+(?:20)?\d\d\b(?!{_UNIT_AFTER})",
        r"(?:\b(?:q[1-4]|h[12]|9m|[1-4]q|[12]h)\s*)?fy\s*'?\d{2,4}"
        rf"(?:[-\u2013/](?:20)?\d\d(?!\d|[.,]\d|{_UNIT_AFTER}))?",
        r"\b(?:q[1-4]|h[12]|9m|[1-4]q|[12]h)\b",
        r"\b\d+[- ](?:months?|quarters?|years?)\b",
        rf"(?<![\u20b9\d.,])\b(?:19|20)\d\d(?:\s*[-\u2013]\s*\d\d)?\b(?!{_UNIT_AFTER})(?![.,]?\d)",
    )
]


@dataclass(frozen=True)
class Quantity:
    """A value normalised to a comparable kind and scale.

    kind: "inr" (rupees, in crore), "pct" (a percentage), "pp" (percentage points,
    including bps / 100), "days", "x" (times), a counted thing ("shares"), any of these
    per something ("inr per gram", in plain rupees), or the raw unit text.
    tolerance: half of the last stated digit, so "about 7" and "6.8" compare equal.
    """

    kind: str
    value: float | None
    tolerance: float = 0.0

    def same_as(self, other: Quantity, magnitude_only: bool = False) -> bool:
        if self.value is None or other.value is None:
            return False
        a, b = self.value, other.value
        if magnitude_only:
            a, b = abs(a), abs(b)
        return abs(a - b) <= max(self.tolerance, other.tolerance) + 1e-9


def parse_numeric(text: str | None) -> float | None:
    """First number in a string ("+3.4", "about 7", "₹2,310 crore", "(45)" = -45)."""
    text = text or ""
    negative = _ACCOUNTING_NEGATIVE_RE.search(text)
    if negative:
        return -float(negative.group(1).replace(",", ""))
    match = _NUMBER_RE.search(text)
    if not match:
        return None
    number = float(match.group("num").replace(",", ""))
    sign = match.group("sign")
    return -number if sign and sign in _DASHES else number


def _decimals(text: str) -> int:
    match = _NUMBER_RE.search(text or "")
    number = match.group("num") if match else ""
    return len(number.partition(".")[2])


_SCALES = [
    (r"\blakh\s+crores?\b", 1e12),
    (r"\bthousand\s+crores?\b", 1e10),
    (r"\bcrores?\b|\bcr\b", 1e7),
    (r"\blakhs?\b|\blacs?\b", 1e5),
    (r"\bbillions?\b|\bbn\b", 1e9),
    (r"\bmillions?\b|\bmn\b", 1e6),
    (r"\bthousands?\b", 1e3),
]
_CURRENCIES = [
    (r"\$|\busd\b|\bdollars?\b", "usd"),
    (r"\u20ac|\beur\b|\beuros?\b", "eur"),
    (r"\u00a3|\bgbp\b", "gbp"),
]
_FOREIGN_BEFORE_RE = re.compile(r"(\$|\busd|\u20ac|\beur|\u00a3|\bgbp)\s*$", re.IGNORECASE)
_CURRENCY_BEFORE_RE = re.compile(
    r"(\$|\busd|\u20ac|\beur|\u00a3|\bgbp|\u20b9|\brs\.?|\binr)\s*$", re.IGNORECASE
)
_COUNTED = re.compile(
    r"\b(share|tonne|unit|customer|employee|store|plant|metre|litre|barrel|mw|gw|mtpa|tpa|kg|km)s?\b"
)


# What a price or rate can be per, by its usual spellings.
_TIMES = {
    "hour": r"hours?|hrs?",
    "day": r"days?",
    "week": r"weeks?",
    "month": r"months?",
    "quarter": r"quarters?",
    "year": r"years?|yrs?|annum",
}
_AMOUNTS = {
    "share": r"(?:equity )?shares?",
    "gram": r"grams?|gms?|g",
    "kg": r"kilograms?|kilos?|kgs?",
    "quintal": r"quintals?",
    "tonne": r"(?:metric )?(?:tonnes?|tons?)|mt",
    "ounce": r"(?:troy )?ounces?|oz",
    "carat": r"carats?",
    "litre": r"lit(?:re|er)s?|ltrs?|l",
    "barrel": r"barrels?|bbls?",
    "metre": r"met(?:re|er)s?",
    "km": r"kilomet(?:re|er)s?|kms?",
    "sq ft": r"(?:sq\.? ?|square )(?:ft|feet|foot)",
    "sq m": r"(?:sq\.? ?|square )(?:m|met(?:re|er)s?)",
    "acre": r"acres?",
    "kwh": r"kwh|kilowatt[- ]hours?",
    "mwh": r"mwh|megawatt[- ]hours?",
    "mw": r"mw|megawatts?",
    "mmbtu": r"mmbtu",
}
_MEASURES = _TIMES | _AMOUNTS
_MEASURE = rf"(?:{'|'.join(_MEASURES.values())})\b"
_COUNT = r"(?:\d[\d,]*\s?)?"  # "per 10 grams"
# "₹48 a litre", but not "₹500 crore a year ago".
_A_MEASURE = (
    rf"\ban?\s+(?={_COUNT}{_MEASURE}(?!\s+(?:ago|earlier|before|back|later|prior|previously)\b))"
)
_PER_RE = re.compile(
    rf"\bper[ -](?!(?:the|its|our|this)\b)|/ ?(?=[a-z]|{_COUNT}{_MEASURE})|{_A_MEASURE}"
)
# What follows a number, up to the next one that is not part of its unit ("per 10 grams").
_BESIDE_RE = re.compile(
    rf"(?:\D|(?<=per )\d[\d,]*|(?<=/)\d[\d,]*(?=\s?{_MEASURE}))*", re.IGNORECASE
)


def _measure(text: str) -> str:
    """What a rate is per, in one spelling: "gms of gold" is "gram", "stores" is "store"."""
    for name, pattern in _MEASURES.items():
        if match := re.match(rf"({_COUNT})(?:{pattern})\b", text):
            return f"{match.group(1).strip()} {name}".strip()
    return re.sub(r"(?<=[a-z]{2}[^\Ws])s$", "", text.strip(" .,;:()"))


def _per(kind: str) -> tuple[str, list[str]]:
    """("inr", ["bed", "day"]) for "inr per bed per day"."""
    top, *rest = re.split(r"(?:^| )per ", kind)
    return top, rest


def is_rate(quantity: Quantity) -> bool:
    return bool(_per(quantity.kind)[1])


def units_agree(a: Quantity, b: Quantity) -> bool:
    """Whether two units can be the same one, perhaps with a part left out.

    "₹7,350" can be "₹7,350 per gram", and "per bed" can be "per bed per day". Two different
    measures of amount ("gram", "kg") or of time ("day", "month") cannot. Other words are
    not compared, because one thing has many names ("store", "outlet").
    """
    (top_a, per_a), (top_b, per_b) = _per(a.kind), _per(b.kind)
    if top_a and top_b and top_a != top_b:
        return False
    for measures in (_TIMES, _AMOUNTS):
        named = [{p for p in per if p.lstrip("0123456789, ") in measures} for per in (per_a, per_b)]
        if all(named) and named[0].isdisjoint(named[1]):
            return False
    return True


def _scale(text: str) -> float | None:
    return next((scale for pattern, scale in _SCALES if re.search(pattern, text)), None)


def _classify(text: str) -> tuple[str, float] | None:
    """Kind and scale named in a piece of text, or None if it names no unit."""
    t = " ".join(text.lower().replace("/-", " ").split())
    if "bps" in t or "basis point" in t:
        return "pp", 0.01
    if "percentage point" in t or re.search(r"\b(pp|ppt|pts?)\b", t):
        return "pp", 1.0
    if "%" in t or re.search(r"\bper\s?cent", t):
        return "pct", 1.0
    top, *rest = _PER_RE.split(t)
    if rest:
        top = top.strip(" -(")
        per = [_measure(part.strip()) for part in rest]
        kind, scale = _classify(top) or (top, 1.0)
        if kind == "inr":
            scale *= 1e7  # a rate is in plain rupees, not in crore
        if not kind and per == ["share"]:
            kind = "inr"
        return " per ".join([kind, *per]).strip(), scale
    scale = _scale(t)
    for pattern, name in _CURRENCIES:
        if re.search(pattern, t):
            return name, scale or 1.0
    counted = _COUNTED.search(t)
    if counted:
        return counted.group(1), scale or 1.0
    if scale:
        return "inr", scale / 1e7
    if re.search(r"\bdays?\b", t):
        return "days", 1.0
    if re.search(r"\b(x|times)\b", t):
        return "x", 1.0
    if re.search(r"\u20b9|\brs\b|\binr\b|\brupees?\b", t):
        return "inr", 1e-7
    return None


def quantity(value: str, unit: str = "") -> Quantity:
    """The first figure in `value`, using the unit written beside it, else `unit`."""
    number = parse_numeric(value)
    match = _NUMBER_RE.search(value or "")
    currency = beside = ""
    if match:
        beside = _BESIDE_RE.match(value[match.end() :]).group().rstrip("(")
        # "$45 million" is dollars although the unit after the number names no currency.
        lead = _CURRENCY_BEFORE_RE.search(value[: match.start("num")])
        currency = lead.group(1) if lead else ""
    # "₹45,00,000" with no unit field is rupees; "₹ 45" with "₹ crore" is crore.
    for text in (beside, unit or ""):
        found = _classify(text) and _classify(f"{currency} {text}")
        if found:
            break
    else:
        found = _classify(value or "")
    kind, scale = found or ((unit or "").strip().lower() or "none", 1.0)
    tolerance = 0.5 * 10 ** -_decimals(value) * scale
    return Quantity(kind, None if number is None else number * scale, tolerance)


def display(value: str, unit: str) -> str:
    """A value with its unit, without repeating a unit the value already names."""
    value, unit = value.strip(), unit.strip()
    if not unit:
        return value
    if _classify(value):
        # "₹2,310" with "₹ crore" names the currency but not the scale.
        bare = re.fullmatch(rf"\W*(?:rs\.?|inr|usd)?\s*{NUMBER}\)?", value, re.IGNORECASE)
        rest = re.sub(r"^(?:\u20b9|\$|rs\.?(?!\w)|inr\b|usd\b)\s*", "", unit, flags=re.IGNORECASE)
        return f"{value} {rest}" if bare and _classify(rest) else value
    if unit.startswith("\u20b9") and "\u20b9" not in value:
        return f"\u20b9{value} {unit[1:].strip()}".strip()
    if unit == "%":
        return f"{value}%"
    return f"{value} {unit}"


@dataclass(frozen=True)
class Figure:
    """A figure as written in running text."""

    text: str
    quantity: Quantity
    has_unit: bool


_PER_WORDS = (
    rf"[\s-]?per[\s-](?!(?:the|its|our|this)\b){_COUNT}(?:{_MEASURE}|[a-z]+\b)"
    rf"|/[a-z]+\b"
    rf"|\s?/\s?{_COUNT}{_MEASURE}"
    rf"|\s{_A_MEASURE}{_COUNT}{_MEASURE}"
)
_FIGURE_RE = re.compile(
    rf"(?:(?P<cur>\bus\$|[\u20b9$\u20ac\u00a3]|\b(?:rs\.?|inr|usd|eur|gbp))\s?|(?<![\w.]))"
    rf"(?P<num>{NUMBER})(?:/-)?"
    r"(?P<unit>\s?%|[\s-]?(?:per\s?cent|bps|basis points?|percentage points?|pp|lakh crores?"
    r"|(?:lakhs?|crores?|cr|millions?|mn|billions?|bn)"
    r"(?: (?:(?:equity )?shares|tonnes|units|customers))?"
    r"|days?|times|x|tonnes|shares|units|mw|gw|per (?:equity )?share)\b)?"
    # Only after a currency or a unit: "12 per store" stays a plain count.
    rf"(?P<per>(?(cur)|(?(unit)|(?!)))(?:{_PER_WORDS})+)?",
    re.IGNORECASE,
)
# The unit after "600-650 crore" or "₹600 to ₹650 crore" belongs to both numbers.
_RANGE_END_RE = re.compile(
    rf"\s?(?:[{_DASH_CLASS}]|to|and)\s?(?=(?:\u20b9|rs\.?|\$)?\s?\d)", re.IGNORECASE
)


_ONES = "one two three four five six seven eight nine".split()
_TEENS = "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORD_VALUES = {
    "zero": 0,
    **{word: i for i, word in enumerate(_ONES + _TEENS, start=1)},
    **{word: 10 * i for i, word in enumerate(_TENS, start=2)},
}
_BELOW_100 = (
    rf"(?:(?:{'|'.join(_TENS)})(?:[- ](?:{'|'.join(_ONES)}))?|{'|'.join(_TEENS + _ONES)}|zero)"
)
_BELOW_1000 = rf"(?:{_BELOW_100} hundred(?: (?:and )?{_BELOW_100})?|{_BELOW_100})"
_WORDED_RE = re.compile(
    rf"\b(?:{_BELOW_1000} thousand(?: (?:and )?{_BELOW_1000})?|{_BELOW_1000})\b", re.IGNORECASE
)


def _worded_value(words: str) -> int:
    total = part = 0
    for word in re.findall(r"[a-z]+", words.lower()):
        if word == "hundred":
            part *= 100
        elif word == "thousand":
            total, part = part * 1000, 0
        elif word != "and":
            part += _WORD_VALUES[word]
    return total + part


def words_to_digits(text: str) -> str:
    """Text with numbers written as words ("Twenty-five stores") changed to digits."""
    return _WORDED_RE.sub(lambda m: str(_worded_value(m.group())), text)


def worded_numbers(text: str) -> set[int]:
    """The numbers that a text writes as words."""
    return {_worded_value(m.group()) for m in _WORDED_RE.finditer(text)}


def strip_dates_and_tags(text: str) -> str:
    """Blank out dates, periods and source tags, which contain digits but no figures."""
    for pattern in _NOT_FIGURES:
        text = pattern.sub(" ", text)
    return text


def figures_in(text: str) -> list[Figure]:
    """Every figure in running text, ignoring dates, periods and source tags."""
    out = []
    text = strip_dates_and_tags(text)
    for match in _FIGURE_RE.finditer(text):
        currency = match.group("cur") or ""
        unit, per = match.group("unit") or "", match.group("per") or ""
        if not (unit or per) and (link := _RANGE_END_RE.match(text, match.end())):
            end = _FIGURE_RE.match(text, link.end())
            if end:
                unit, per = end.group("unit") or "", end.group("per") or ""
        unit_text = unit.strip(" -") if unit else currency
        if per or _FOREIGN_BEFORE_RE.search(currency):
            unit_text = f"{currency} {unit}{per}"
        number = match.group("num").rstrip(",")
        out.append(
            Figure(
                text=" ".join(match.group().split()).rstrip(","),
                quantity=quantity(number, unit_text),
                has_unit=bool(unit_text),
            )
        )
    return out


def normalise_text(text: str) -> str:
    """One spelling for spaces, dashes and quotation marks."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(f"[{_DASH_CLASS}]", "-", text)
    text = re.sub("[\u2018\u2019\u201b\u2032]", "'", text)
    return re.sub("[\u201c\u201d\u201f\u2033]", '"', text)
