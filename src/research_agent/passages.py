"""Find the passages of a document that no extracted fact quotes, or quotes without using."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from .figures import MONTHS, normalise_text

# Words that must be left unquoted for a passage to be worth a second reading. In a table
# row "Own land" or "31 March 2030" can be a whole fact.
MIN_WORDS_IN_TEXT = 4
MIN_WORDS_IN_ROW = 2

_TABLE_RULE_RE = re.compile(r"\s*\|?[\s:|-]*-{3}[\s:|-]*")
_SENTENCE_END_RE = re.compile(
    r"(?<=[.!?])(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bRs\.)\s+(?=[*_\"(]*[A-Z])"
)
_DATE_RE = re.compile(rf"(?:\b\d{{1,2}} )?\b(?:{MONTHS}) (?:19|20)\d{{2}}\b", re.IGNORECASE)
# "**Notes to the accounts**" on a line of its own. A bold sentence ends with a full stop.
_BOLD_HEADING_RE = re.compile(r"(\*\*|__)[^*_]*[^*_.!?](?:\1|:\1|\1:)")
_BLOCK_START_RE = re.compile(r"\s*(?:[-*+]|\d+\.)\s")


@dataclass(frozen=True)
class Passage:
    """A sentence or table row, as written, with the table's column names.

    `dates` are the dates in it that no fact states.
    """

    text: str
    columns: str = ""
    dates: tuple[str, ...] = ()


def plain_layout(text: str) -> str:
    """Text with formatting removed, so a quote can be compared with its source.

    Only layout changes: markdown marks, table bars, spacing, dash and quote styles,
    thousands separators, and case. Words, digits, signs and brackets are kept.
    """
    text = normalise_text(text)
    text = re.sub(r"^[ \t]*>+", " ", text, flags=re.MULTILINE)
    text = re.sub(r"[*_`]", "", text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"[|#:;,]", " ", text)
    text = re.sub(r"\u20b9\s+", "\u20b9", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _split(body: str) -> list[tuple[Passage, int]]:
    """The body in order, with the words each part needs. 0 marks headings and the like."""
    parts: list[tuple[Passage, int]] = []
    lines, paragraph, columns = body.splitlines(), [], ""

    def close() -> None:
        if paragraph:
            text = "\n".join(paragraph)
            needed = 0 if _BOLD_HEADING_RE.fullmatch(text) else MIN_WORDS_IN_TEXT
            parts.extend((Passage(s), needed) for s in _SENTENCE_END_RE.split(text))
            paragraph.clear()

    for i, line in enumerate(lines):
        in_table = line.count("|") >= 2
        if not line.strip() or in_table or line.startswith("#") or _BLOCK_START_RE.match(line):
            close()
        if not in_table:
            columns = ""
        if in_table:
            is_rule = bool(_TABLE_RULE_RE.fullmatch(line))
            is_header = i + 1 < len(lines) and bool(_TABLE_RULE_RE.fullmatch(lines[i + 1]))
            if is_header:
                columns = line.strip()
            needed = 0 if is_rule or is_header else MIN_WORDS_IN_ROW
            parts.append((Passage(line.strip(), columns), needed))
        elif line.startswith("#"):
            parts.append((Passage(line), 0))
        elif line.strip():
            paragraph.append(line.strip())
    close()
    return parts


def _months(text: str) -> set[str]:
    """The months named in a text, such as "may 2029" for "31 May 2029"."""
    found = (m.group().lower().split()[-2:] for m in _DATE_RE.finditer(text))
    return {f"{month[:3]} {year}" for month, year in found}


def _unstated_dates(text: str, said: str) -> tuple[str, ...]:
    dates = [m.group() for m in _DATE_RE.finditer(" ".join(text.split()))]
    return tuple(d for d in dict.fromkeys(dates) if not _months(d) <= _months(said))


def unquoted_passages(
    body: str, quotes: Sequence[str], said: Sequence[str] | None = None
) -> list[Passage]:
    """Sentences and table rows with words that no quote covers, or a date that is not used.

    `said` is what each fact says, in the order of `quotes`. A fact can quote a whole table
    row and give only its revenue, so quoting a date is not enough.
    """
    parts = [(part, plain_layout(part.text), needed) for part, needed in _split(body)]
    parts = [(part, plain, needed) for part, plain, needed in parts if plain]
    text = " ".join(plain for _, plain, _ in parts)
    covered = bytearray(len(text))
    for quote in quotes:
        q = plain_layout(quote).rstrip(". ")
        start = text.find(q) if q else -1
        while start != -1:
            covered[start : start + len(q)] = b"\x01" * len(q)
            start = text.find(q, start + 1)

    left, position = [], 0
    for part, plain, needed in parts:
        rest = "".join(" " if covered[position + i] else char for i, char in enumerate(plain))
        position += len(plain) + 1
        dates: tuple[str, ...] = ()
        if needed and said is not None:
            near = [s for q, s in zip(quotes, said, strict=True) if _overlap(q, plain)]
            dates = _unstated_dates(part.text, " ".join(near)) if near else ()
        if needed and (dates or _words(rest) >= needed):
            left.append(replace(part, dates=dates))
    return left


def _overlap(quote: str, plain: str) -> bool:
    q = plain_layout(quote).rstrip(". ")
    return bool(q) and (q in plain or plain.rstrip(". ") in q)


def _words(text: str) -> int:
    """Words and numbers in a text, or 0 if it has only numbers, such as unused columns."""
    words = re.findall(r"[^\W_]+(?:[.'-][^\W_]+)*", text)
    return len(words) if any(re.search(r"[^\W\d_]{2}", w) for w in words) else 0
