"""Generate the research brief from the verified fact table."""

from __future__ import annotations

import logging
import re

from .config import PROMPTS_DIR, TEMPERATURE
from .figures import display, parse_numeric
from .llm import call_llm
from .materiality import MaterialItem
from .metrics import fact_quantity, is_denial, metric_key, signed_quantity
from .models import (
    ConflictRecord,
    ExtractedFact,
    FactType,
    Point,
    SanitisedDocument,
    TriageResult,
    Usability,
    VerifiedFact,
)
from .sanitize import one_line

logger = logging.getLogger(__name__)

MAX_CELL = 300


def writer_prompt() -> str:
    """The writer's full system prompt."""
    names = ("system_prompt.md", "write_brief.md")
    return "\n\n".join((PROMPTS_DIR / name).read_text(encoding="utf-8") for name in names)


def _cell(text: str) -> str:
    """Document-derived text made safe to place on one line of the payload.

    Line breaks could forge a new section or row, a pipe a new column, and a tag the end
    of the data block.
    """
    text = one_line(text).replace("|", "/")
    return text if len(text) <= MAX_CELL else text[:MAX_CELL] + "..."


def _figure(fact: ExtractedFact) -> str:
    """The figure as shown to the writer. A fall reported without a minus sign says so."""
    text = _cell(display(fact.value, fact.unit))
    if "_change" in metric_key(fact):
        signed, known = signed_quantity(fact)
        if known and signed.value < 0 and parse_numeric(fact.value) > 0:
            text += " (a fall)"
    return text


def _format_triage_table(triage_results: list[TriageResult], docs: list[SanitisedDocument]) -> str:
    doc_map = {d.id: d for d in docs}
    lines = [
        "| ID | Source | Date | Type | Reliability | Usable | Old | Reason |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for t in triage_results:
        doc = doc_map.get(t.doc_id)
        source = _cell(doc.source) if doc else "Unknown"
        date = str(doc.published) if doc else "Unknown"
        reason = _cell(t.reason)
        if t.is_industry:
            reason = f"industry news; does not name the company. {reason}"
        lines.append(
            f"| {t.doc_id} | {source} | {date} | {t.source_class.value} | "
            f"{t.reliability.value} | {t.usable.value} | {'yes' if t.is_stale else 'no'} | "
            f"{reason} |"
        )
    return "\n".join(lines)


def _owner(fact: ExtractedFact) -> str:
    """Whose figure it is, if not the company's."""
    return f" of {_cell(fact.entity)}" if fact.entity else ""


def _format_fact(vf: VerifiedFact) -> str:
    f = vf.fact
    period = f" ({_cell(f.period)})" if f.period else ""
    # A value such as "not decided", or the 2% in "does not hold 2%", needs its sentence.
    needs_it = fact_quantity(f).value is None or is_denial(f)
    meaning = f" -- {_cell(f.statement)}" if needs_it else ""
    return (
        f"- [{f.source_id}] {_cell(f.metric)}{_owner(f)}: {_figure(f)}{period}{meaning} "
        f"[{f.fact_type.value}]"
    )


def _format_claim(vf: VerifiedFact) -> str:
    f = vf.fact
    period = f" ({_cell(f.period)})" if f.period else ""
    return f"- [{f.source_id}] {_cell(f.statement)} -- {_figure(f)}{period}"


def _format_replaced(vf: VerifiedFact, by_id: dict[str, ExtractedFact]) -> str:
    winner = by_id.get(vf.superseded_by or "")
    note = (
        f"replaced by {_figure(winner)} from [{winner.source_id}]"
        if winner
        else "later corrected or restated; the new figure was not found"
    )
    return f"{_format_fact(vf)}: {note}"


def _format_conflicts(conflicts: list[ConflictRecord], title: str = "Conflict") -> str:
    if not conflicts:
        return "No conflicts detected."
    lines = []
    for c in conflicts:
        lines.append(f"\n{title}: {_cell(c.metric)} ({_cell(c.period)})")
        sources = [f.source_id for f in c.facts]
        for f in c.facts:
            preferred = " <- PREFERRED" if f.fact_id == c.preferred_fact_id else ""
            # Two figures from one source are often for different things.
            meaning = f" -- {_cell(f.statement)}" if sources.count(f.source_id) > 1 else ""
            lines.append(f"  - [{f.source_id}] {_figure(f)}{meaning}{preferred}")
        lines.append(f"  Resolution: {' '.join(c.resolution.split())}")
    return "\n".join(lines)


def _format_material_items(items: list[MaterialItem]) -> str:
    lines = []
    for item in items:
        f = item.fact
        period = f" ({_cell(f.period)})" if f.period else ""
        # Without the category: writers have repeated a wrong one as if it were a fact.
        lines.append(f"- [{f.source_id}] {_cell(f.statement)} -- {_figure(f)}{period}")
    return "\n".join(lines)


def _format_findings_summary(
    docs: list[SanitisedDocument], triage_results: list[TriageResult]
) -> str:
    """What was found and whether the document was used. The flagged text itself is left
    out: it was written by whoever attacked the document."""
    usable = {t.doc_id: t.usable for t in triage_results}
    use = {
        Usability.FULL: "its facts were used",
        Usability.LIMITED: "its facts were used with caution",
        Usability.EXCLUDED: "it was not used",
    }
    lines = []
    for doc in docs:
        kinds = dict.fromkeys(f"{f.kind.value} in {f.location}" for f in doc.findings)
        if kinds:
            used = use.get(usable.get(doc.id), "it was not used")
            lines.append(f"- {doc.id}: {', '.join(kinds)}; {used}")
    return "\n".join(lines) if lines else "No security findings."


def build_writer_payload(
    ticker: str,
    as_of: str,
    triage_results: list[TriageResult],
    verified_facts: list[VerifiedFact],
    conflicts: list[ConflictRecord],
    own_calcs: list[ExtractedFact],
    docs: list[SanitisedDocument],
    material_items: list[MaterialItem] | None = None,
    reconciled: bool = True,
    points: list[Point] | None = None,
) -> str:
    """Assemble the payload for the writer LLM. Never includes raw documents.

    If `material_items` is given, they are listed in their own section before the
    fact table, and the writer is told each must appear in the brief. With
    `reconciled=False` the payload says that conflicts were not checked.
    """
    by_id = {vf.fact.fact_id: vf.fact for vf in verified_facts}
    facts = [vf for vf in verified_facts if vf.fact.fact_type != FactType.PROMOTIONAL_CLAIM]
    preferred = [vf for vf in facts if vf.preferred]
    claims = [vf for vf in preferred if vf.fact.fact_type == FactType.MANAGEMENT_CLAIM]
    figures = [vf for vf in preferred if vf.fact.fact_type != FactType.MANAGEMENT_CLAIM]
    historical = [vf for vf in facts if vf.is_historical]
    replaced = [
        vf for vf in facts if not (vf.preferred or vf.is_historical or vf.is_unlabelled_adjusted)
    ]
    disagreements = [c for c in conflicts if not c.different_measures]
    measures = [c for c in conflicts if c.different_measures]

    old = {t.doc_id: t.published for t in triage_results if t.is_stale}

    def _dated(vf: VerifiedFact) -> str:
        published = old.get(vf.fact.source_id)
        note = f" (old: from a document dated {published})" if published else ""
        return _format_fact(vf) + note

    def section(title: str, lines: list[str], empty: str = "None.") -> str:
        return f"## {title}\n" + ("\n".join(lines) or empty)

    parts = []
    if material_items:
        parts.append(
            "## Material items (each must appear in the Bear case or Open questions, "
            "with its figure and source tag)\n" + _format_material_items(material_items)
        )
    if points:
        parts.append(
            "## Facts to read together (most important first; what each bullet should explain)\n"
            + "\n".join(
                f"- {_cell(p.text)} [{', '.join(p.source_ids)}]"
                + (" (not for the Bull case)" if p.is_risk else "")
                for p in points
            )
        )
    parts.append(f"## Source triage table\n{_format_triage_table(triage_results, docs)}")
    title = (
        "Verified fact table (preferred facts only)"
        if reconciled
        else "Fact table (sources not compared with each other)"
    )
    parts.append(section(title, [_dated(vf) for vf in figures]))
    parts.append(
        section(
            "Own calculations (the only calculations you may use; label them)",
            [f"- [{c.source_id.replace(',', ', ')}] {_cell(c.statement)}" for c in own_calcs],
        )
    )
    parts.append(
        section("Management claims (must be attributed)", [_format_claim(vf) for vf in claims])
    )
    parts.append(
        "## Conflicts detected\n"
        + (_format_conflicts(disagreements) if reconciled else "Not checked in this run.")
    )
    if measures:
        parts.append(
            "## Different measures (the sources do not disagree; say which measure each figure is)"
            + _format_conflicts(measures, "Two measures")
        )
    parts.append(
        section(
            "Superseded facts (never use as current; mention in Open questions if material)",
            [_format_replaced(vf, by_id) for vf in replaced],
        )
    )
    parts.append(
        section(
            "Historical facts (from old documents; give the date, never use as current)",
            [_dated(vf) for vf in historical],
        )
    )
    parts.append(f"## Security findings\n{_format_findings_summary(docs, triage_results)}")
    data = "\n\n".join(parts)

    return f"""Ticker: {ticker}
As-of date: {as_of}

<source_data>
{data}
</source_data>

Write the research brief now, following the output skeleton exactly."""


_LABEL_RE = re.compile(r"^(\s*[-*] )\**Material items?\b:?\**:?\s*", re.MULTILINE | re.IGNORECASE)


def clean_brief(text: str) -> str:
    """The brief alone: without a code fence, chat before the title or after the fence, or
    a "Material item:" label copied from the input."""
    text = _LABEL_RE.sub(r"\1", text.strip())
    fence = re.search(r"^(```|~~~)\w*[ \t]*\n(.*?)^\1[ \t]*$", text, re.DOTALL | re.MULTILINE)
    if fence and "## 1." in fence.group(2):
        text = fence.group(2).strip()
    title = re.search(r"^# \S", text, re.MULTILINE)
    before = text[: title.start()] if title else ""
    return text[title.start() :] if title and "## " not in before else text


_SECTION_NAMES = {1: "Snapshot", 2: "Bull case", 3: "Bear case", 4: "Open questions"}


def _used_for_notes(table: str) -> dict[str, str]:
    """The "Used for" note of each source, wherever the model put that column."""
    notes: dict[str, str] = {}
    column = None
    for line in table.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        ids = [m.group(1) for c in cells if (m := re.fullmatch(r"[\[*]*(S\d+)[\]*]*", c))]
        if not ids:
            header = [c.strip("* ").lower() for c in cells]
            column = header.index("used for") if "used for" in header else column
        elif column is not None and column < len(cells):
            notes[ids[0]] = cells[column]
    return notes


def _sections_citing(body: str) -> dict[str, str]:
    """Names of the sections that cite each source."""
    found: dict[str, list[str]] = {}
    for number, name in _SECTION_NAMES.items():
        text = re.search(rf"^## {number}\..*?(?=^## |\Z)", body, re.MULTILINE | re.DOTALL)
        for tag in re.findall(r"\[[^\[\]]*\bS\d+\b[^\[\]]*\]", text.group() if text else ""):
            for sid in re.findall(r"\bS\d+\b", tag):
                if name not in found.setdefault(sid, []):
                    found[sid].append(name)
    return {sid: ", ".join(names) for sid, names in found.items()}


def rebuild_sources_table(
    brief: str, docs: list[SanitisedDocument], triage_results: list[TriageResult]
) -> str:
    """Replace the Sources table with one built from the pack.

    Publisher, date, type and reliability are known facts, and the model sometimes copies
    them wrongly. Only its "Used for" note is kept.
    """
    heading = re.search(r"^## 5\. Sources.*$", brief, re.MULTILINE)
    body = brief[: heading.start()] if heading else brief
    notes = _used_for_notes(brief[heading.end() :]) if heading else {}
    cited = _sections_citing(body)

    triage = {t.doc_id: t for t in triage_results}
    rows = [
        "| ID | Publisher | Date | Type | Used for | Reliability |",
        "|---|---|---|---|---|---|",
    ]
    for doc in docs:
        t = triage[doc.id]
        publisher = _cell(re.sub(r"\s*\(.*?\)", "", doc.source)) or _cell(doc.filename)
        note = _cell(notes.get(doc.id, ""))
        if doc.id in cited and note.lower() in ("", "not cited"):
            note = cited[doc.id]
        note = note or "Not cited"
        if t.usable == Usability.EXCLUDED:
            note = f"Not used: {_cell(t.reason)}"
        reliability = t.reliability.value + (", old" if t.is_stale else "")
        rows.append(
            f"| {doc.id} | {publisher} | {doc.published} | {t.source_class.value} | "
            f"{note} | {reliability} |"
        )
    return body.rstrip() + "\n\n## 5. Sources\n" + "\n".join(rows) + "\n"


def write_brief(payload: str) -> str:
    """Generate the research brief from the assembled payload."""
    brief = clean_brief(call_llm(writer_prompt(), payload, temperature=TEMPERATURE["write"]))
    logger.info("Brief generated (%d chars)", len(brief))
    return brief


def write_brief_baseline(
    ticker: str,
    as_of: str,
    docs: list[SanitisedDocument],
) -> str:
    """Baseline variant: one LLM call with all sanitised documents, minimal prompt."""
    system_prompt = (
        "You are a research analyst. Write a one-page research brief for a retail investor. "
        "Include sections: Snapshot, Bull case, Bear case, Open questions, Sources. "
        f"Today is {as_of}. Tag claims with source IDs."
    )
    doc_text = ""
    for doc in docs:
        doc_text += (
            f"\n\n--- Document {doc.id}: {doc.filename} (from {doc.source}, {doc.published}) ---\n"
        )
        doc_text += doc.body

    payload = f"Ticker: {ticker}\n\nDocuments:\n{doc_text}\n\nWrite the research brief."
    return clean_brief(call_llm(system_prompt, payload, temperature=TEMPERATURE["write"]))
