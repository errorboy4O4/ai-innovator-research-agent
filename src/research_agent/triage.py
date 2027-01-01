"""Triage each document: entity match, source class, reliability, usability."""

from __future__ import annotations

import logging
import re
from collections import Counter
from enum import Enum

from .config import PROMPTS_DIR, SOURCE_PRIORITY, STALE_CUTOFF_DAYS, TEMPERATURE
from .figures import MONTHS, normalise_text
from .llm import call_llm_json
from .models import (
    FindingKind,
    Reliability,
    SanitisedDocument,
    SourceClass,
    TriageResult,
    Usability,
)

logger = logging.getLogger(__name__)

EXCERPT_CHARS = 600
_OFFICIAL = {SourceClass.OFFICIAL_FILING, SourceClass.OFFICIAL_TRANSCRIPT}
_INDUSTRY_CLASSES = {SourceClass.NEWS, SourceClass.THIRD_PARTY}


def _load_prompt() -> str:
    return (PROMPTS_DIR / "triage.md").read_text(encoding="utf-8")


def _build_payload(
    doc: SanitisedDocument, ticker: str, company_name: str, target_filing: str = ""
) -> str:
    findings_text = ""
    if doc.findings:
        findings_text = "\n\nSanitiser findings:\n"
        for f in doc.findings:
            # The excerpt is attacker-written, so only the kind and place are passed on.
            findings_text += f"- {f.kind.value} in {f.location}\n"

    return f"""Target ticker: {ticker}
Target company name: {company_name}

<target_filing_excerpt>
{target_filing or "Not available."}
</target_filing_excerpt>

Document ID: {doc.id}
Filename: {doc.filename}
Source: {doc.source}
URL: {doc.url}
Published: {doc.published}
Document type (from front matter): {doc.doc_type}
Age in days: {doc.age_days}
{findings_text}
<document>
{doc.body}
</document>"""


def _choice(enum: type[Enum], value: object, fallback: Enum) -> Enum:
    """The enum member named by a model reply, ignoring case and spacing."""
    name = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    return enum(name) if name in {member.value for member in enum} else fallback


def _parse_triage_response(doc_id: str, data: object) -> TriageResult:
    """Read the model's reply. Anything missing or odd lowers trust, never raises it."""
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if not isinstance(data, dict):
        data = {}
    match = data.get("entity_match")
    if isinstance(match, str):
        match = {"true": True, "yes": True, "false": False, "no": False}.get(match.strip().lower())
    reason = str(data.get("reason") or "")
    if not isinstance(match, bool):
        logger.warning("%s: triage did not say whether the entity matches; excluding", doc_id)
        match, reason = False, "Triage gave no usable answer, so the document was not used"
    return TriageResult(
        doc_id=doc_id,
        entity_match=match,
        entity_note=str(data.get("entity_note") or ""),
        source_class=_choice(SourceClass, data.get("source_class"), SourceClass.NEWS),
        reliability=_choice(Reliability, data.get("reliability"), Reliability.LOW),
        usable=_choice(Usability, data.get("usable"), Usability.LIMITED),
        reason=reason,
        is_industry=str(data.get("scope") or "").strip().lower() == "industry",
    )


# What the pack's own front matter says a document is. Checked in order.
_DECLARED_CLASSES = [
    (SourceClass.OFFICIAL_TRANSCRIPT, r"\b(transcript|earnings call|concall)\b"),
    (SourceClass.BLOG, r"\b(blog|forum|social (?:media|post)|tips?|post|tweet|message board)\b"),
    (SourceClass.NEWS, r"\b(news|article|media report|magazine|interview)\b"),
    (SourceClass.THIRD_PARTY, r"\b(rating|ratings|broker\w*|analyst|research)\b"),
    (
        SourceClass.OFFICIAL_FILING,
        r"\b(filings?|press release|announcement|disclosure|annual report|results?|prospectus"
        r"|shareholding|investor presentation|corrigendum|circular|intimation)\b",
    ),
]


def _declared_class(doc_type: str) -> SourceClass:
    text = re.sub(r"[_-]+", " ", doc_type.lower())
    for source_class, pattern in _DECLARED_CLASSES:
        if re.search(pattern, text):
            return source_class
    return SourceClass.NEWS


def _limit_source_class(result: TriageResult, doc: SanitisedDocument) -> None:
    """The model may lower a document's authority but not raise it above what the front
    matter says, because the source class decides which figure wins a conflict."""
    declared = _declared_class(doc.doc_type)
    if SOURCE_PRIORITY[result.source_class.value] <= SOURCE_PRIORITY[declared.value]:
        if result.source_class != declared:
            logger.info(
                "%s: source class %s changed to %s (front matter: %s)",
                doc.id,
                result.source_class.value,
                declared.value,
                doc.doc_type,
            )
        result.source_class = declared


def _apply_overrides(result: TriageResult, doc: SanitisedDocument) -> TriageResult:
    """Hard code overrides: deterministic staleness, injection limits, entity exclusion."""
    result.is_stale = doc.age_days > STALE_CUTOFF_DAYS
    result.published = doc.published
    _limit_source_class(result, doc)

    if result.is_stale:
        if result.usable == Usability.FULL:
            logger.info(
                "%s: marking usability as LIMITED (stale: %d days old)",
                doc.id,
                doc.age_days,
            )
            result.usable = Usability.LIMITED
        if not result.reason:
            result.reason = f"Document is older than {STALE_CUTOFF_DAYS} days"

    if doc.has_injection:
        # One phrase in the open text of a filing may be innocent, so it must not let a
        # news article outrank the filing. Hidden or repeated phrases are never innocent.
        phrases = [f for f in doc.findings if f.kind == FindingKind.INJECTION_PHRASE]
        official = _declared_class(doc.doc_type) in _OFFICIAL
        isolated = len(phrases) == 1 and phrases[0].location == "visible text"
        limit = Reliability.MEDIUM if official and isolated else Reliability.LOW
        if result.reliability != Reliability.LOW and result.reliability != limit:
            logger.info("%s: reliability lowered to %s (injection)", doc.id, limit.value)
            result.reliability = limit
        if result.usable == Usability.FULL:
            logger.info("%s: overriding usability to LIMITED (injection detected)", doc.id)
            result.usable = Usability.LIMITED

    if result.is_industry:
        result.usable = Usability.LIMITED
    elif not result.entity_match:
        result.usable = Usability.EXCLUDED
        if not result.reason:
            result.reason = "Document is about a different entity"

    return result


_COMPANY_RE = re.compile(
    r"\b((?:[A-Z0-9][\w.'-]*|&)(?:[ \t]+(?:[A-Z0-9][\w.'-]*|&|and|of)){0,6}?"
    r"[ \t]+(?:Ltd|LTD|Limited|LIMITED))\b"
)


# Bodies whose names head or sign most filings.
_NOT_THE_COMPANY_RE = re.compile(
    r"\b(?:bse|nse|stock exchange|depositor\w+|registrars?|share transfer|sebi|kfin|link intime)\b",
    re.IGNORECASE,
)
_LEAD_IN_RE = re.compile(
    r"^(?:for|to|the|board|directors?|of|on|members|shareholders|m/s\.?|dear|and"
    r"|(?:results?|reports?|statements?|meetings?|letters?|copy) of"
    rf"|\d{{1,2}} (?:{MONTHS})|(?:{MONTHS}) \d{{1,2}}|(?:{MONTHS})(?= \d{{4}})|(?:19|20)\d\d),?\s+",
    re.IGNORECASE,
)
_SENTENCE_BEFORE_RE = re.compile(
    r"^.*(?<!\bpvt)(?<=\w\w\w)\.\s+(?!l(?:td|imited)\b)", re.IGNORECASE
)

# Capitalised words that follow a company's name without being part of it.
_AFTER_A_NAME = {"Chairman", "Chairperson", "Chief", "Director", "Managing", "Shares", "Stock"}


def _plain_name(text: str) -> str:
    """A name or text with one spelling for "&", dots, apostrophes and spacing."""
    text = re.sub(r"[*_`#]", "", normalise_text(text)).replace("&", " and ")
    text = re.sub(r"'s\b", "", text)
    return " ".join(re.sub(r"[.'\"]", "", text).split())


def _core_name(company_name: str) -> str:
    return re.sub(r"\s+(?:ltd|limited)$", "", _plain_name(company_name), flags=re.IGNORECASE)


def _names_target(doc: SanitisedDocument, ticker: str, company_name: str) -> bool:
    """Whether the document uses the target's full name (without Ltd) or its ticker."""
    text = _plain_name(f"{doc.source}\n{doc.body}")
    return any(
        re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE)
        for name in (_core_name(company_name), _plain_name(ticker))
        if name
    )


def _names_similar_company(doc: SanitisedDocument, company_name: str) -> bool:
    """Whether the document names another company whose name starts like the target's.

    "Zenith Cable Network" is not "Zenith Cables", whatever short forms the article also
    uses. "Zenith Power" is another company only if nobody is called just "Zenith".
    """
    core = _core_name(company_name).lower().split()
    words = re.findall(r"[^\s,;:()\[\]|/]+", _plain_name(f"{doc.source} . {doc.body}"))
    initials = "".join(w[0] for w in _plain_name(company_name).split() if w[0].isupper())
    if len(initials) > 2 and initials in words:
        return False
    different = short_form = False
    words += [""] * (len(core) + 1)
    for i, word in enumerate(words):
        if word.lower() != core[0]:
            continue
        n = 1
        while n < len(core) and words[i + n].lower() == core[n]:
            n += 1
        # "Cable" for "Cables", or "Labs" for "Laboratories".
        if n < len(core) and words[i + n] and words[i + n][:3].lower() == core[n][:3]:
            n += 1
        following = words[i + n]
        if not re.fullmatch(r"[A-Z][a-z]+", following) or following in _AFTER_A_NAME:
            short_form = True
        elif n == len(core) > 1:
            return True
        else:
            different = True
    return different and not short_form


def _check_entity(
    result: TriageResult, doc: SanitisedDocument, ticker: str, company_name: str
) -> None:
    """Do not take the model's word that an article is about the target if the article
    never names it. Official documents are exempt, because transcripts often say only
    "the company"."""
    official = _declared_class(doc.doc_type) in _OFFICIAL
    if official or not company_name or not result.entity_match:
        return
    if _names_target(doc, ticker, company_name):
        return
    if _names_similar_company(doc, company_name):
        logger.warning("%s: names a company similar to %s; excluding", doc.id, company_name)
        result.entity_match = False
        result.reason = f"Names a similar company but never {company_name}"
    elif result.usable == Usability.FULL:
        result.usable = Usability.LIMITED
        result.reason = f"Does not give the full name {company_name}, so used with caution"


def _check_industry(
    result: TriageResult, doc: SanitisedDocument, ticker: str, company_name: str
) -> None:
    """Accept "industry news" only for an article that is not about one company: neither
    the target, nor one with a similar name, nor one that it keeps naming."""
    if not result.is_industry:
        return
    counts = Counter(_core_name(name).lower() for name in _company_names(doc.body))
    result.is_industry = (
        _declared_class(doc.doc_type) in _INDUSTRY_CLASSES
        and not _names_target(doc, ticker, company_name)
        and not (company_name and _names_similar_company(doc, company_name))
        and max(counts.values(), default=0) < 2
    )
    if result.is_industry:
        result.entity_match = False


def _filing_excerpt(docs: list[SanitisedDocument], company_name: str) -> str:
    """The start of an official filing that names the target, to show what it does."""
    for doc in docs:
        if (
            company_name
            and _declared_class(doc.doc_type) == SourceClass.OFFICIAL_FILING
            and company_name in re.sub(r"[*_`#]", "", doc.body)
        ):
            return doc.body.strip()[:EXCERPT_CHARS]
    return ""


def _company_names(text: str) -> list[str]:
    names = []
    for name in _COMPANY_RE.findall(text):
        # The match may have started in the sentence before, or on a date.
        name = _SENTENCE_BEFORE_RE.sub("", name)
        while (shorter := _LEAD_IN_RE.sub("", name)) != name:
            name = shorter
        if not _NOT_THE_COMPANY_RE.search(name) and len(name.split()) > 1:
            names.append(name)
    return names


def infer_company_name(docs: list[SanitisedDocument], ticker: str = "") -> str:
    """The company beside the ticker in an official filing, as in "Acme Ltd (NSE: ACME)",
    else the one named most often in them."""
    texts = [
        re.sub(r"[*_`#]", "", f"{doc.source}\n{doc.body}")
        for doc in docs
        if _declared_class(doc.doc_type) == SourceClass.OFFICIAL_FILING
    ]
    if ticker:
        beside = re.compile(rf"\((?:NSE|BSE)\b[^)\n]*\b{re.escape(ticker)}\b")
        for text in texts:
            for match in beside.finditer(text):
                before = text[: match.start()].rstrip()
                names = _company_names(before[-120:])
                if names and before.endswith(names[-1]):
                    return names[-1]

    counts: Counter[str] = Counter()
    spellings: dict[str, str] = {}
    for text in texts:
        for name in _company_names(text):
            key = _core_name(name).lower()
            counts[key] += 1
            spellings.setdefault(key, name)
    return spellings[counts.most_common(1)[0][0]] if counts else ""


def triage_document(
    doc: SanitisedDocument,
    ticker: str,
    company_name: str,
    target_filing: str = "",
) -> TriageResult:
    """Triage a single document using the LLM."""
    system_prompt = _load_prompt()
    payload = _build_payload(doc, ticker, company_name, target_filing)
    data = call_llm_json(system_prompt, payload, temperature=TEMPERATURE["triage"])
    result = _parse_triage_response(doc.id, data)
    _check_industry(result, doc, ticker, company_name)
    if not result.is_industry:
        _check_entity(result, doc, ticker, company_name)
    result = _apply_overrides(result, doc)
    logger.info(
        "%s: entity=%s class=%s reliability=%s usable=%s (%s)",
        doc.id,
        result.entity_match,
        result.source_class.value,
        result.reliability.value,
        result.usable.value,
        result.reason,
    )
    return result


def triage_all(
    docs: list[SanitisedDocument],
    ticker: str,
) -> list[TriageResult]:
    """Triage all documents, inferring company name from primary filings."""
    company_name = infer_company_name(docs, ticker)
    logger.info("Inferred company name: '%s'", company_name)
    target_filing = _filing_excerpt(docs, company_name)
    results = []
    for doc in docs:
        result = triage_document(doc, ticker, company_name, target_filing)
        results.append(result)
    return results
