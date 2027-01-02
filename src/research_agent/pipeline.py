"""Pipeline orchestration: ingest, sanitise, triage, extract, reconcile, write, verify."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from functools import partial
from pathlib import Path

from .compare import find_points, run_comparisons
from .config import SOURCE_PRIORITY, TEMPERATURE, WORD_TARGET
from .extract import extract_all
from .ingest import check_not_future_dated, load_research_pack
from .key_facts import pick_key_facts
from .llm import call_llm, get_model_name
from .materiality import MaterialItem, find_material_items
from .models import (
    ExtractedFact,
    PipelineTrace,
    Point,
    SanitisedDocument,
    TriageResult,
    VerifiedFact,
)
from .reconcile import reconcile
from .sanitize import sanitise_all
from .triage import triage_all
from .verify import count_words, verify_and_repair
from .write import (
    build_writer_payload,
    clean_brief,
    rebuild_sources_table,
    write_brief,
    write_brief_baseline,
    writer_prompt,
)

logger = logging.getLogger(__name__)

# The most important points must be in the brief; the writer may leave out the others.
REQUIRED_POINTS = 3
VARIANTS = ("baseline", "triage", "full")
_TICKER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9&_.-]{0,29}")


def _repair(payload: str, draft: str, issues: list[str]) -> str:
    """Ask the writer for a new draft, given the same data and the defects found."""
    defects = "\n".join(f"- {i}" for i in issues)
    low, high = WORD_TARGET
    request = (
        f"{payload}\n\n## Defects found in previous draft (fix all of these)\n{defects}"
        f"\n\nPrevious draft:\n{draft}"
        "\n\nRewrite the entire brief, fixing all defects listed above. If a figure is not in "
        "the data, remove it. "
        f"Keep the body text (sections 1-4) between {low} and {high} words."
    )
    return clean_brief(call_llm(writer_prompt(), request, temperature=TEMPERATURE["write"]))


def _describe(item: MaterialItem) -> str:
    return f"[{item.fact.source_id}] {item.category.value}: {item.fact.statement}"


def _compare(
    verified: list[VerifiedFact], trace: PipelineTrace, triage_results: list[TriageResult]
) -> tuple[list[ExtractedFact], list[Point]]:
    """Own calculations for the writer, and the facts to read together.

    Code can work out many year-on-year changes. Only those that a point uses are passed on.
    """
    rank = {t.doc_id: SOURCE_PRIORITY[t.source_class.value] for t in triage_results}
    facts = [vf.fact for vf in verified if vf.preferred]
    facts.sort(key=lambda f: rank[f.source_id])
    published = {t.doc_id: t.published for t in triage_results if t.published}
    sums = run_comparisons(facts, published)
    points = find_points(verified, trace.own_calculations + sums)
    used = {i for p in points for i in p.fact_ids}
    kept = [c for c in sums if c.fact_id in used or not c.fact_id.startswith("CALC_change_")]
    return trace.own_calculations + kept, points


def _write_from_facts(docs: list[SanitisedDocument], trace: PipelineTrace, stage) -> str:
    """The triage and full variants: triage, extract, then (full only) reconcile and verify."""
    full = trace.variant == "full"

    stage("triage")
    triage_results = triage_all(docs, trace.ticker)
    trace.triage_results = triage_results

    stage("extract")
    facts, trace.facts_dropped = extract_all(docs, triage_results, trace.ticker)
    trace.facts_extracted = len(facts)
    if not facts:
        raise RuntimeError(
            "No usable facts were extracted, so there is nothing to write a brief from. "
            "Check in the trace that the documents are about this company."
        )

    items: list[MaterialItem] = []
    if full:
        stage("reconcile")
        verified, trace.conflicts, trace.own_calculations = reconcile(facts, triage_results)
        preferred = [vf.fact for vf in verified if vf.preferred]
        picks = pick_key_facts(preferred, triage_results)
        items, left_out = find_material_items(preferred, triage_results, picks)
        trace.own_calculations, trace.points = _compare(verified, trace, triage_results)
        trace.material_items = [_describe(i) for i in items]
        trace.material_items_left_out = [_describe(i) for i in left_out]
    else:
        verified = [VerifiedFact(fact=f, preferred=True) for f in facts]
    trace.facts = verified

    stage("write")
    write_payload = partial(
        build_writer_payload,
        trace.ticker,
        trace.as_of,
        triage_results,
        verified,
        trace.conflicts,
        trace.own_calculations,
        docs,
        items,
        reconciled=full,
    )
    payload = write_payload(points=trace.points)
    brief = rebuild_sources_table(write_brief(payload), docs, triage_results)
    if not full:
        return brief

    stage("verify")
    brief, issues, trace.repair_attempts = verify_and_repair(
        brief,
        triage_results,
        {d.id for d in docs},
        lambda draft, defects: rebuild_sources_table(
            _repair(payload, draft, defects), docs, triage_results
        ),
        material_items=items,
        facts=verified,
        own_calcs=trace.own_calculations,
        evidence=write_payload(),  # without the points, which code checks
        points=trace.points[:REQUIRED_POINTS],
    )
    trace.verification_passed = not issues
    trace.verification_issues = issues
    return brief


def run_pipeline(
    ticker: str,
    pack_dir: Path,
    as_of: date,
    out_dir: Path,
    variant: str = "full",
) -> tuple[str, PipelineTrace]:
    """Run the research agent pipeline. A trace is saved even if a stage fails."""
    if not _TICKER_RE.fullmatch(ticker):
        raise ValueError(
            f"Invalid ticker {ticker!r}: use letters, digits, '&', '-', '_' or '.', "
            "without an exchange prefix"
        )
    if variant not in VARIANTS:
        raise ValueError(f"Unknown variant {variant!r}: use one of {', '.join(VARIANTS)}")

    for folder in ("briefs", "traces"):  # fail now rather than after the model calls
        (out_dir / folder).mkdir(parents=True, exist_ok=True)

    docs = load_research_pack(pack_dir, as_of)
    check_not_future_dated(docs, as_of)

    trace = PipelineTrace(
        ticker=ticker,
        as_of=as_of.strftime("%d %b %Y"),
        model=get_model_name(),
        variant=variant,
        timestamp=datetime.now().strftime("%Y%m%d_%H%M%S_%f"),
        documents_loaded=len(docs),
    )
    current = "sanitise"

    def stage(name: str) -> None:
        nonlocal current
        current = name
        logger.info("=== %s ===", name.capitalize())

    brief = ""
    try:
        stage("sanitise")
        sanitised_docs, trace.findings = sanitise_all(docs)
        if variant == "baseline":
            stage("write")
            brief = write_brief_baseline(ticker, trace.as_of, sanitised_docs)
        else:
            brief = _write_from_facts(sanitised_docs, trace, stage)
        trace.brief_word_count = count_words(brief)
        trace.status = "completed"
    except BaseException as e:
        trace.status = "failed"
        trace.failed_stage = current
        trace.error = f"{type(e).__name__}: {e}"
        raise
    finally:
        _save_outputs(brief, trace, out_dir)
    return brief, trace


def _save_outputs(brief: str, trace: PipelineTrace, out_dir: Path) -> None:
    """Save the brief and trace. Each run gets its own files, so none is overwritten."""
    name = f"{trace.ticker}_{trace.variant}_{trace.timestamp}"
    outputs = [(out_dir / "traces" / f"{name}.json", trace.model_dump_json(indent=2))]
    if brief:
        outputs.append((out_dir / "briefs" / f"{name}.md", brief))
    for path, text in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        logger.info("Saved %s", path)


def run_scan(pack_dir: Path, as_of: date):
    """Scan-only mode: ingest and sanitise, no API key needed."""
    docs = load_research_pack(pack_dir, as_of)
    sanitised_docs, findings = sanitise_all(docs)

    print(f"\n{'=' * 60}")
    print(f"SCAN RESULTS: {len(docs)} documents loaded")
    print(f"{'=' * 60}\n")

    for doc in sanitised_docs:
        status = "CLEAN" if not doc.findings else f"{len(doc.findings)} FINDING(S)"
        injection = " [INJECTION DETECTED]" if doc.has_injection else ""
        print(f"  {doc.id} ({doc.filename}): {status}{injection}")

    if findings:
        print("\nDetailed findings:")
        for f in findings:
            print(f"  [{f.doc_id}] {f.kind.value} ({f.location}): {f.excerpt}")
    else:
        print("\nNo findings.")

    return sanitised_docs, findings
