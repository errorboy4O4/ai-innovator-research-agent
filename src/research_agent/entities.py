"""Work out whether a figure is about the whole company, a part of it, or another company.

A results release also gives figures for a subsidiary, an acquired business, a state or a
product line. They have the same metric and period as the company's own, so without the
name they look like a second, conflicting value.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Set

from .figures import normalise_text, strip_dates_and_tags
from .metrics import fact_quantity, is_measure_name, metric_key
from .models import ExtractedFact, FactStatus, SanitisedDocument
from .periods import canonical_period

INDUSTRY = "the industry"
# In "Profit includes a gain on spare land", the profit is the company's, not the land's.
_OWN_PROFIT_RE = re.compile(
    r"(?:the )?(?:[\w'’-]+ ){0,3}(?:profit|ebitda|pat|pbt)\b.{0,60}?\binclud", re.IGNORECASE
)
# A name such as "Old mill land sale" is an event, not an owner.
_EVENT_RE = re.compile(r"\b(?:sale|disposal|gain|loss|receipt|item|write-?off)\b", re.IGNORECASE)
_INDUSTRY_RE = re.compile(r"^(?:the\s+)?(?:overall\s+)?(?:industry|sector|market)$", re.IGNORECASE)

_LEGAL_SUFFIX_RE = re.compile(
    r"[\s,]+(?:\(?(?:pvt|private|india)\)?\.?\s+)?(?:ltd|limited|llp|inc|plc)\b\.?$", re.IGNORECASE
)
_COMPANY_NAME_RE = re.compile(
    r"\b[A-Z][\w&'-]*(?:[ \t]+(?:[A-Z][\w&'-]*|&|and|of)){0,5}?"
    r"(?:[ \t]+(?:Pvt|Private)\.?)?[ \t]+(?:Ltd|Limited|LLP)\b"
)
# Words an extraction may give for the company itself.
_SELF_RE = re.compile(
    r"^(?:the\s+)?(?:none|n/?a|null|company|group|parent|consolidated|standalone|whole|entire|total"
    r"|overall)\b",
    re.IGNORECASE,
)
# First words too common to stand for a company on their own.
_COMMON_FIRST_WORDS = set(
    "the a an all and bharat bank board central east eastern first general global great india "
    "indian international national new north northern of south southern state united west "
    "western".split()
)
# "Sales to this customer were". One customer, not "sales to customers".
_ONE_CUSTOMER_RE = re.compile(
    r"(?:the )?(?:sales|revenues?|supplies|billings?) (?:to|from) (?:[\w'’-]+ ){0,4}"
    r"(?:customer|client|buyer)\b(?! \w*(?:segment|group|type))",
    re.IGNORECASE,
)
_DEAL_METRIC_RE = re.compile(r"acqui|purchase_|consideration|stake|merger|divest")
_PURCHASE = r"(?:acquisition|consolidation|addition|inclusion|merger|purchase|sale|demerger)"


def _words(name: str) -> list[str]:
    """Words of a name in lower case, without a plural or possessive ending."""
    text = re.sub(r"['’]s?\b", "", normalise_text(name).lower())
    return [w.rstrip("s") for w in re.findall(r"[\w&-]+", text)]


def _core(name: str) -> str:
    return _LEGAL_SUFFIX_RE.sub("", " ".join(name.split())).strip(" ,.")


def _is_company(name: str, company_name: str) -> bool:
    """Whether a name is the company's own, in full or shortened from the end."""
    words, own = _words(_core(name)), _words(_core(company_name))
    return bool(own) and own[: len(words)] == words


def other_companies(docs: list[SanitisedDocument], company_name: str) -> list[str]:
    """Names, without "Ltd", of the other companies that the documents mention."""
    found: dict[str, str] = {}
    for doc in docs:
        for match in _COMPANY_NAME_RE.findall(re.sub(r"[*_`#]", "", normalise_text(doc.body))):
            name = _core(match)
            # The match may have started on a capitalised word before the name.
            while name.split() and name.split()[0].lower() in {"the", "for", "of", "and", "our"}:
                name = name.partition(" ")[2]
            if name and not _is_company(name, company_name):
                found.setdefault(name.lower(), name)
    return list(found.values())


def _short_form(name: str, company_name: str) -> str:
    first = name.split()[0]
    own = _words(company_name)
    usable = (
        len(first) > 3 and first.lower() not in _COMMON_FIRST_WORDS and _words(first)[:1] != own[:1]
    )
    return first if usable else name


def _clause_with_value(fact: ExtractedFact, text: str) -> str:
    """The part of the statement that holds the figure, not the reason given for it."""
    number = re.search(r"\d[\d,]*(?:\.\d+)?", fact.value)
    for clause in re.split(r"[,;]\s", text):
        if number and re.search(rf"(?<![\d.]){re.escape(number.group())}(?![\d.])", clause):
            return clause
    return text


def _is_subject(fact: ExtractedFact, names: list[str]) -> bool:
    """Whether the statement gives the figure as this company's: "Acme's revenue was",
    "revenue of Acme", "Acme contributed". A mention for another reason does not count."""
    text = normalise_text(fact.statement)
    name = "(?:" + "|".join(re.escape(normalise_text(n)) for n in names) + ")"
    if re.search(rf"\b{name}\b", fact.metric.replace("_", " "), re.IGNORECASE):
        return True
    if _DEAL_METRIC_RE.search(fact.metric.lower()):
        return bool(re.search(rf"\b{name}\b", text))
    if re.match(rf"(?:The )?{name}\b(?!(?:'s?)? (?:\w+ )?{_PURCHASE}\b)", text):
        return True
    clause = _clause_with_value(fact, text)
    return bool(
        re.search(rf"(?<!\w){name}'s? (?!(?:\w+ )?{_PURCHASE}\b)", clause)
        or re.search(rf"(?<!{_ENDS_IN_PURCHASE})\b(?:of|at) {name}\b", clause)
    )


# A lookbehind needs a fixed width, so it checks the last letters: "...tion of", "...ger of".
_ENDS_IN_PURCHASE = r"(?:tion|sion|rger|hase|sale) "


def assign_entities(
    facts: list[ExtractedFact],
    docs: list[SanitisedDocument],
    company_name: str,
    industry_sources: Set[str] = frozenset(),
) -> None:
    """Set each fact's `entity` to the part or other company it is about, or to nothing.

    The model's answer is used only if the fact has that name; otherwise the statement is
    checked for the other companies in the pack, and then for a part of this one. Facts
    from `industry_sources` are about the industry unless they name a company.
    """
    known = other_companies(docs, company_name)
    short = {name: _short_form(name, company_name) for name in known}

    for fact in facts:
        given, fact.entity = _core(fact.entity), ""
        if _INDUSTRY_RE.match(given):
            fact.entity = INDUSTRY
            continue
        own_profit = _OWN_PROFIT_RE.match(fact.statement)
        if _EVENT_RE.search(given) or (own_profit and given not in own_profit.group()):
            given = ""
        text = f"{fact.metric.replace('_', ' ')} {fact.statement} {fact.quote}"
        if given and not _SELF_RE.match(given) and not _is_company(given, company_name):
            if set(_words(given)[:1]) <= set(_words(text)):
                same = [n for n in known if _words(n)[: len(_words(given))] == _words(given)]
                fact.entity = same[0] if len(same) == 1 else given
                continue
        for name in known:
            shared = [n for n in known if short[n] == short[name]]
            names = [name] if len(shared) > 1 else [name, short[name]]
            if _is_subject(fact, names):
                fact.entity = name
                break
        if not fact.entity and any(
            _ONE_CUSTOMER_RE.match(_clause_with_value(fact, normalise_text(said)))
            for said in (fact.statement, fact.quote)
        ):
            fact.entity = "one customer"
        if not fact.entity and fact.source_id in industry_sources:
            fact.entity = INDUSTRY

    _assign_parts(facts, docs, company_name)


# --- parts of the company ---------------------------------------------------------------

_SUBJECT_END_RE = re.compile(
    r"\b(?:was|were|is|are|stood|came|rose|fell|grew|reached|increased|declined|decreased|totall?ed)\b"
)
_PLACE_RE = re.compile(
    r"\b(?:in|from|at|of|for) (?:the )?((?:[A-Z][\w&-]*)(?: (?:[A-Z][\w&-]*|and|&))*)"
    r"(?: (?:state|region|zone|segment|division|business|market))?\s*$"
)
# Words for a version of the total, or for a place too wide to be a part of it.
_NOT_A_PART_RE = re.compile(
    r"\b(?:total|consolidated|standalone|reported|restated|revised|corrected|adjusted|earlier"
    r"|previous\w*|original\w*|old|new|current|india|all[- ]india)\b",
    re.IGNORECASE,
)


def _can_be_part(name: str, fact: ExtractedFact, company_name: str) -> bool:
    plain = re.sub(r"\b(?:quarter|half|year|months?)\b", " ", strip_dates_and_tags(name))
    words = _words(plain)
    return (
        len(re.sub(r"[^A-Za-z]", "", plain)) > 2
        and not _NOT_A_PART_RE.search(name)
        and not _SELF_RE.match(name)
        and not _is_company(name, company_name)
        and not is_measure_name(plain)
        and not set(words) & set(_words(fact.metric.replace("_", " ")))
    )


def _row_label(fact: ExtractedFact) -> str:
    """The first cell of a quoted table row."""
    cells = [c.strip(" *") for c in normalise_text(fact.quote).split("|")]
    cells = [c for c in cells if c]
    return cells[0] if len(cells) > 1 else ""


def _named_part(fact: ExtractedFact, company_name: str) -> str:
    """The part named as the subject of the statement: "Revenue in Kerala was ..."."""
    text = normalise_text(fact.statement)
    verb = _SUBJECT_END_RE.search(text)
    subject = text[: verb.start()] if verb else ""
    label = _row_label(fact)
    if label and re.search(rf"(?<!\w){re.escape(label)}(?!\w)", subject, re.IGNORECASE):
        name = label
    else:
        place = _PLACE_RE.search(subject)
        name = place.group(1) if place else ""
    return name if name and _can_be_part(name, fact, company_name) else ""


def _adds_up(parts: list[ExtractedFact], group: list[ExtractedFact]) -> bool:
    """Whether the parts sum to another figure in the group."""
    quantities = [fact_quantity(f) for f in parts]
    total, slack = sum(q.value for q in quantities), sum(q.tolerance for q in quantities)
    ids = {f.fact_id for f in parts}
    others = [fact_quantity(f) for f in group if f.fact_id not in ids]
    return any(abs(q.value - total) <= slack + q.tolerance for q in others)


def _assign_parts(
    facts: list[ExtractedFact], docs: list[SanitisedDocument], company_name: str
) -> None:
    """Name the state, region or product line of figures that would otherwise conflict.

    Only figures that disagree are looked at. One is a part if its statement names the
    part, or if it is one of several table rows that add up to another figure.
    """
    published = {d.id: d.published for d in docs}
    groups: dict[tuple, list[ExtractedFact]] = defaultdict(list)
    for fact in facts:
        quantity = fact_quantity(fact)
        if fact.entity or quantity.value is None or fact.status == FactStatus.SUPERSEDED:
            continue
        period = canonical_period(fact.period, published.get(fact.source_id))
        groups[metric_key(fact), period, quantity.kind].append(fact)

    for group in groups.values():
        first = fact_quantity(group[0])
        if all(fact_quantity(f).same_as(first) for f in group):
            continue
        for fact in group:
            fact.entity = _named_part(fact, company_name)
        unnamed = [f for f in group if not f.entity]
        for source in dict.fromkeys(f.source_id for f in unnamed):
            rows = {
                label: f
                for f in unnamed
                if f.source_id == source
                and (label := _row_label(f))
                and _can_be_part(label, f, company_name)
            }
            if len(rows) > 1 and _adds_up(list(rows.values()), unnamed):
                for label, fact in rows.items():
                    fact.entity = label
