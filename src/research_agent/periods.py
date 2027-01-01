"""Turn the many ways of writing a reporting period into one comparable key.

Uses the Indian fiscal year (April to March): "Q1 FY27", "quarter ended 30 June 2026"
and "as of Jun 2026" are all "q1 fy27". Spans are kept apart: "9m fy27", "h1 fy27",
"fy27" and "ttm q3 fy27" are different periods.
"""

from __future__ import annotations

import calendar
import re
from datetime import date

from .figures import MONTHS, normalise_text

_MONTH_NAMES = [
    "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec",
]  # fmt: skip

_START = r"(?<![a-z0-9])"
_FY_RE = re.compile(
    r"(?:fy|f\.y\.|financial year|fiscal year|fiscal)\s*'?\s*(\d{4}|\d{2})(?!\d)"
    r"(?:\s*[-/]\s*(\d{4}|\d{2})(?!\d))?"
)
_FY_RANGE_RE = re.compile(r"\bfy\s*'?\d{2,4}\s*(?:-|/|to|and)\s*fy\s*'?\d")
_BARE_FY_RE = re.compile(r"\b(20\d\d)\s*[-/]\s*(\d{4}|\d{2})\b(?!\s*[-/]\s*\d)")
_QUARTERS = [
    re.compile(
        rf"{_START}q\s?{n}(?!\d)|{_START}{n}q(?!\d)|\b(?:{word})[- ](?:quarter|qtr)\b"
        rf"|\b(?:quarter|qtr)[- ]?{n}(?!\d|\s*(?:{MONTHS}))"
    )
    for n, word in enumerate(["first|1st", "second|2nd", "third|3rd", "fourth|4th"], start=1)
]
_SPANS = [
    ("9m", re.compile(rf"{_START}9\s?m(?![a-eg-z])|\b(nine|9)[- ]months?\b")),
    ("h1", re.compile(rf"{_START}(h\s?1|1h)(?!\d)|\b(first|1st)[- ]half\b")),
    ("h2", re.compile(rf"{_START}(h\s?2|2h)(?!\d)|\b(second|2nd)[- ]half\b")),
    ("half", re.compile(r"\bhalf[- ]year(ly)?\b|\b(six|6)[- ]months?\b")),
    ("year", re.compile(r"\byear(ly)?\b|\bannual\b|\b(twelve|12)[- ]months?\b")),
]
_TTM_RE = re.compile(r"\b(ttm|ltm|trailing|(last|past) (twelve|12) months)\b")
_PREVIOUS_YEAR_RE = re.compile(
    r"\b(previous|prior|preceding|last) (financial |fiscal )?year\b|\byear[- ]ago\b"
    r"|\ba year earlier\b"
)
_DATE_RE = re.compile(
    r"\b(?P<y1>20\d\d)-(?P<m1>\d{1,2})-\d{1,2}\b"
    r"|\b\d{1,2}[/.-](?P<m2>\d{1,2})[/.-](?P<y2>20\d\d)\b"
    rf"|\b(?P<name>{MONTHS})\b\.?(?:\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?!\d))?"
    r"(?:,?\s*(?P<y3>20\d\d)|\s?['-]\s?(?P<y4>\d\d)\b)?"
)
_SPAN_END_MONTH = {"h1": 9, "h2": 3, "9m": 12}
_QUARTER_END_MONTH = {1: 6, 2: 9, 3: 12, 4: 3}


def _fiscal_year(month: int, year: int) -> int:
    """Indian fiscal year (April to March) that a calendar month falls in."""
    return year + 1 if month >= 4 else year


def _latest_year_ending(month: int, ref: date) -> int:
    """Calendar year of the latest month-end of `month` on or before `ref`."""
    year = ref.year
    if date(year, month, calendar.monthrange(year, month)[1]) > ref:
        year -= 1
    return year


def _find_fiscal_year(s: str) -> tuple[int | None, bool]:
    """(four-digit fiscal year, whether the text is unusable, such as a range of years)."""
    if _FY_RANGE_RE.search(s):
        return None, True
    match = _FY_RE.search(s) or _BARE_FY_RE.search(s)
    if not match:
        return None, False
    first = 2000 + int(match.group(1)) % 100
    if not match.group(2):
        return first, False
    second = 2000 + int(match.group(2)) % 100
    if second == first + 1:
        return second, False
    # "2024-06" is a year and month, not a fiscal year; "FY25-30" is a range.
    return None, match.re is _FY_RE


def _find_dates(s: str) -> list[tuple[int, int | None]]:
    """(month, year or None) for each date or month named, in order."""
    dates = []
    for m in _DATE_RE.finditer(s):
        if m.group("name"):
            month = _MONTH_NAMES.index(m.group("name")[:3]) + 1
            year = m.group("y3") or (m.group("y4") and f"20{m.group('y4')}")
        else:
            month, year = int(m.group("m1") or m.group("m2")), m.group("y1") or m.group("y2")
        if 1 <= month <= 12:
            dates.append((month, int(year) if year else None))
    return dates


def _key(span: str, fiscal_year: int) -> str:
    return f"{span} fy{fiscal_year % 100:02d}".strip()


def _from_range(start: int, end: int, fiscal_year: int) -> str | None:
    months = (end - start) % 12 + 1
    if months == 3 and end % 3 == 0:
        return _key(f"q{(end - 4) % 12 // 3 + 1}", fiscal_year)
    spans = {(4, 6): "h1", (10, 6): "h2", (4, 9): "9m", (4, 12): ""}
    span = spans.get((start, months))
    return None if span is None else _key(span, fiscal_year)


def _resolve(s: str, ref: date | None, years_back: int) -> str | None:
    fy, unusable = _find_fiscal_year(s)
    if unusable:
        return None
    dates = _find_dates(s)
    quarters = [n for n, pattern in enumerate(_QUARTERS, start=1) if pattern.search(s)]
    span = next((name for name, pattern in _SPANS if pattern.search(s)), None)
    if len(quarters) > 1 or (quarters and span not in (None, "year")):
        return None

    end_month = dates[-1][0] if dates else None
    end_year = dates[-1][1] if dates else None

    def fiscal(month: int) -> int | None:
        """The fiscal year stated in the text, else the latest one before `ref`."""
        if fy:
            return fy
        if end_year:
            return _fiscal_year(month, end_year)
        if ref and not re.search(r"\b20\d\d\b", s):
            return _fiscal_year(month, _latest_year_ending(month, ref)) - years_back
        return None

    if quarters:
        year = fiscal(_QUARTER_END_MONTH[quarters[0]])
        return _key(f"q{quarters[0]}", year) if year else None

    if len(dates) > 1:
        start_month, start_year = dates[0]
        if start_month == end_month:
            return None
        if start_year and end_year:
            length = (end_year - start_year) * 12 + end_month - start_month + 1
            if not 1 <= length <= 12:
                return None
        year = fiscal(end_month)
        return _from_range(start_month, end_month, year) if year else None

    if span == "half":
        span = {9: "h1", 3: "h2"}.get(end_month or 0)
        if span is None:
            return None
    if span in _SPAN_END_MONTH:
        year = fiscal(_SPAN_END_MONTH[span])
        return _key(span, year) if year else None

    if span == "year" and "quarter" not in s:
        if end_month == 3 and (fy or end_year):
            return _key("", fy or end_year)
        return _key("", fy) if fy and not end_month else None

    if end_month:
        year = fiscal(end_month)
        if not year:
            return None
        if "month of" in s or (end_month % 3 and "quarter" not in s):
            calendar_year = year - 1 if end_month >= 4 else year
            return f"{_MONTH_NAMES[end_month - 1]} {calendar_year}"
        return _key(f"q{(end_month - 4) % 12 // 3 + 1}", year)

    if re.search(r"\b(quarter|qtr|half)", s):
        # Part of a year, but not clear which part.
        return None
    return _key("", fy) if fy else None


def months_in(text: str) -> set[tuple[int, int]]:
    """(month, year) of every date in a text that gives its year."""
    found = _find_dates(" ".join(normalise_text(text or "").lower().split()))
    return {(month, year) for month, year in found if year}


def canonical_period(text: str, ref: date | None = None) -> str:
    """Normalise a period string to a comparable key (see the module docstring).

    A period with no year ("April-June quarter", "Q3") is resolved with `ref`, the
    document's publication date, to the latest such period ending on or before it.
    Anything that cannot be read safely is returned lower-cased and unchanged.
    """
    s = " ".join(normalise_text(text or "").lower().split())
    # A price "before 1 July" and one "from 1 July" are for different times.
    if before := re.match(r"(?:before|prior to|until|till|up to) (?=.*\d)", s):
        return f"before {canonical_period(s[before.end() :], ref)}"
    years_back = 0
    body = s
    if _PREVIOUS_YEAR_RE.search(s):
        body = _PREVIOUS_YEAR_RE.sub(" ", s)
        years_back = 1
    ttm = _TTM_RE.search(body)
    if ttm:
        body = _TTM_RE.sub(" ", body)
    key = _resolve(body, ref, years_back)
    if key is None:
        return s
    return f"ttm {key}" if ttm else key


def year_earlier(key: str) -> str | None:
    """The same period one year before a canonical key, or None if it is not one."""
    match = re.fullmatch(r"(.*?)(fy)?(\d{2,4})", key)
    if not match or not re.fullmatch(r"(?:.* )?fy\d\d|[a-z]{3} 20\d\d", key):
        return None
    prefix, fy, digits = match.groups()
    return f"{prefix}{fy or ''}{int(digits) - 1:0{len(digits)}d}"


def recency(key: str) -> tuple[int, int, int]:
    """Sort key for picking the most useful period: full years, then quarters, then newest."""
    match = re.fullmatch(r"(?:(q[1-4]|h[12]|9m) )?fy(\d\d)", key)
    if not match:
        return (0, 0, 0)
    span, year = match.group(1) or "", int(match.group(2))
    kind = 3 if not span else 2 if span.startswith("q") else 1
    return (kind, year, int(span[1]) if span.startswith("q") else 0)
