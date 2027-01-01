"""Check that a brief does not present an order, penalty or case as open if it has ended."""

from __future__ import annotations

import re

from .figures import MONTHS, figures_in
from .models import ExtractedFact, FactStatus, FactType, VerifiedFact
from .periods import months_in
from .sanitize import one_line

# What a fact or a bullet can be about.
_KINDS = {
    "closure": (
        r"\bclosures?\b|\bclosed\b(?! (?:its|the|an?) (?:investig|probe|case|inquiry))|\bshut\b"
    ),
    "ban": r"\b(?:bans?|banned|embargo|moratorium|debarred|barr(?:ed|ing))\b",
    "penalty": r"\bpenalt\w+(?! clauses?)|\bfine[ds]?\b",
    "suspension": r"\bsuspen(?:sion|ded)\b",
    "demand": r"\b(?:tax|gst|duty|excise|customs)\b[^.;]{0,20}\bdemand\b|\bdemand (?:order|notice)",
    "case": (
        r"\binvestigat\w+|\bprobes?\b|\binquiry\b|\bcases? (?:against|over|about)\b|\blitigation\b"
        r"|\blawsuits?\b|\bproceedings\b|\bshow[- ]cause\b|\barbitration\b"
    ),
}
_ENDED = (
    r"\b(?:revoked|revocation|lifted|quashed|set aside|overturned|rescinded|vacated|annulled"
    r"|struck down|withdrawn|withdrew|waived|settled|stayed"
    r"|dropped(?! (?:from|to)\b| by (?:\w+ )?[\d₹])|dismissed(?! (?:by|as)\b)"
    r"|closed (?:its|the|an?) (?:investigation|probe|case|inquiry)"
    r"|(?:investigation|probe|case|inquiry|inquirie)s?\b(?: [\w'’-]+){0,5}"
    r" (?:has|have|had|was|were)(?: been)? closed)\b"
)
# "The penalty was upheld and the appeal dismissed": the order stands, or stands again.
_STANDS_RE = re.compile(r"\b(?:upheld|upholds|reinstated|restored|reimposed|re-imposed)\b", re.I)
# Other ways in which a bullet can say that the matter is over.
_OVER = rf"{_ENDED}|\b(?:resum\w+|reopened|normal(?:ly)?|no longer|cleared)\b"
# "Not yet lifted", "asked for it to be quashed". "may" in lower case, because May is a month.
_NOT_YET_RE = re.compile(
    r"\b(?:not|never|nor|if|once|until|unless|(?-i:may)|might|could|would|will|should|seek\w*"
    r"|sought|ask\w*|request\w*|appl(?:y|ied)|expect\w*|hop(?:e|es|ing)|plan(?:s|ned)|to be"
    r"|to have|wants?|refus\w+)\b[^.;,]*$",
    re.IGNORECASE,
)
_ONLY_IF_RE = re.compile(r"\W*(?:only )?(?:if|once|when|unless|subject to)\b", re.IGNORECASE)
# If an appeal is dismissed or a stay is lifted, the order stands.
_CHALLENGE = r"(?<!on )\b(?:appeals?|petitions?|pleas?|writ|challenge|objections?|stay)\b"
_CHALLENGE_BEFORE_RE = re.compile(rf"{_CHALLENGE}(?:(?!\band\b)[^.;,])*$", re.IGNORECASE)
_CHALLENGE_AFTER_RE = re.compile(
    rf"\s+(?!and\b|on\b|after\b)(?:[\w'’-]+\s+){{0,4}}?{_CHALLENGE}", re.IGNORECASE
)
_REGULATOR_RE = re.compile(
    r"\b(?:sebi|rbi|cci|irdai|trai|cerc|dgca|cdsco|fssai|nppa|ngt|nclt|nclat|sfio)\b"
    r"|pollution control board|enforcement directorate|fire department",
    re.IGNORECASE,
)
_NAME_RE = re.compile(r"\b(?:[A-Z][a-z]{3,}|[A-Z]{3,})\b")
_NOT_A_NAME = set(
    "pollution control board commission commissioner court high supreme tribunal appellate "
    "securities exchange state government ministry department company order limited unit plant "
    "this that these there when after following under operations".split()
) | set(MONTHS.split("|"))


def _ends(text: str, pattern: str) -> bool:
    for m in re.finditer(pattern, text, re.IGNORECASE):
        before, after = text[: m.start()], text[m.end() :]
        if not (
            _NOT_YET_RE.search(before)
            or _ONLY_IF_RE.match(after)
            or _CHALLENGE_BEFORE_RE.search(before)
            or _CHALLENGE_AFTER_RE.match(after)
        ):
            return True
    return False


def _kinds(text: str) -> set[str]:
    return {kind for kind, pattern in _KINDS.items() if re.search(pattern, text, re.IGNORECASE)}


def has_ended(statement: str) -> bool:
    """Whether the statement says that an order, penalty, demand or case has ended."""
    return bool(_kinds(statement)) and not _STANDS_RE.search(statement) and _ends(statement, _ENDED)


def _same_matter(statement: str, line: str) -> bool:
    """Whether a bullet is about the matter: the same kind, and a name, amount or date in
    common. Another regulator, or a later date, means another matter."""
    if not _kinds(statement) & _kinds(line):
        return False
    ours, theirs = (
        {m.group().lower() for m in _REGULATOR_RE.finditer(t)} for t in (statement, line)
    )
    dates, line_dates = ({(year, month) for month, year in months_in(t)} for t in (statement, line))
    if (ours and theirs and not ours & theirs) or (
        dates and line_dates and max(line_dates) > max(dates)
    ):
        return False
    names = {n.lower() for n in _NAME_RE.findall(statement)} - _NOT_A_NAME
    return bool(
        names & set(re.findall(r"\w+", line.lower()))
        or dates & line_dates
        or any(
            a.quantity.kind == b.quantity.kind == "inr" and a.quantity.same_as(b.quantity)
            for a in figures_in(statement)
            for b in figures_in(line)
        )
    )


def _usable(vf: VerifiedFact) -> bool:
    f: ExtractedFact = vf.fact
    return (
        vf.preferred
        and f.fact_type != FactType.PROMOTIONAL_CLAIM
        and f.status != FactStatus.SUPERSEDED
    )


def check_ended_matters(brief: str, facts: list[VerifiedFact]) -> list[str]:
    """A bullet about an order, penalty, demand or case that has ended must say so."""
    ended = [vf.fact for vf in facts if _usable(vf) and has_ended(vf.fact.statement)]
    if not ended:
        return []
    issues = []
    for line in re.split(r"^##\s*5\b", brief, maxsplit=1, flags=re.MULTILINE)[0].splitlines():
        if _ends(line, _OVER):
            continue
        fact = next((f for f in ended if _same_matter(f.statement, line)), None)
        if fact:
            issues.append(
                f"This matter has ended: '{one_line(fact.statement)[:300]}' [{fact.source_id}]. "
                f"Say so in the same bullet: '{line.strip()[:80]}'"
            )
    return issues
