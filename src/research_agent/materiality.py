"""Pick out material items that a brief must not leave out.

A fact table can hold 100+ facts, and the writer only has room for a few bullets.
Items that change how a reader should judge the company (related-party transactions,
one-off gains, contingent liabilities, regulatory action, auditor events) are selected
here in code, passed to the writer in their own section, and checked in the brief.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from .models import (
    ExtractedFact,
    FactStatus,
    FactType,
    SourceClass,
    TriageResult,
    Usability,
)


class MaterialCategory(str, Enum):
    AUDITOR_EVENT = "auditor_event"
    RELATED_PARTY = "related_party"
    CONTINGENT_LIABILITY = "contingent_liability"
    ONE_OFF_ITEM = "one_off_item"
    REGULATORY_ACTION = "regulatory_action"


@dataclass
class MaterialItem:
    fact: ExtractedFact
    category: MaterialCategory


# Checked in this order: the first match decides the category.
_PATTERNS: list[tuple[MaterialCategory, re.Pattern[str]]] = [
    (
        MaterialCategory.AUDITOR_EVENT,
        re.compile(
            r"auditor|emphasis of matter|qualified opinion|modified opinion|disclaimer of opinion"
        ),
    ),
    (
        MaterialCategory.RELATED_PARTY,
        re.compile(
            r"related[- ]part|inter[- ]?corporate (deposit|loan)|\bicd\b"
            r"|loan to (a |an |the )?(promoter|director|group)"
            # A promoter or director counts only with a transaction, not a shareholding.
            r"|(promoter|director).{0,30}\b(loan|deposit|advance|guarantee|lent|lend"
            r"|transaction|purchase|payment|paid|rent|royalt)"
            r"|\b(loan|deposit|advance|guarantee|lent|lend|transaction|purchase|payment|paid"
            r"|rent|royalt)\w*\b.{0,40}(promoter|director)"
        ),
    ),
    (
        MaterialCategory.CONTINGENT_LIABILITY,
        re.compile(
            r"contingent liabilit|tax demand|demand (order|notice)|\bdemand of\b|show[- ]cause"
            r"|litigation|claim against|arbitration"
        ),
    ),
    (
        MaterialCategory.ONE_OFF_ITEM,
        re.compile(
            r"exceptional|one[- ]?off|one[- ]time|non[- ]recurring|extraordinary"
            r"|(gain|profit) on (the )?sale"
        ),
    ),
    (
        MaterialCategory.REGULATORY_ACTION,
        re.compile(r"penalt|closure order|regulator|debarred|suspension of|ban on"),
    ),
]
_CATEGORY_ORDER = [c for c, _ in _PATTERNS]
_PROMOTIONAL_CLASSES = {SourceClass.BLOG, SourceClass.PROMOTIONAL}
MAX_ITEMS = 8


def categorise(fact: ExtractedFact) -> MaterialCategory | None:
    """Category from the extraction flag if valid, otherwise from keywords."""
    flag = fact.flag.strip().lower()
    if flag in {c.value for c in MaterialCategory}:
        return MaterialCategory(flag)
    text = f"{fact.metric.replace('_', ' ')} {fact.statement}".lower()
    for category, pattern in _PATTERNS:
        if pattern.search(text):
            return category
    return None


def _eligible(fact: ExtractedFact, triage: TriageResult | None) -> bool:
    return (
        triage is not None
        and triage.usable != Usability.EXCLUDED
        and triage.source_class not in _PROMOTIONAL_CLASSES
        and not triage.is_stale
        and fact.fact_type not in {FactType.PROMOTIONAL_CLAIM, FactType.OWN_CALCULATION}
        and fact.status != FactStatus.SUPERSEDED
    )


def _dedupe_key(item: MaterialItem) -> tuple[str, str]:
    from .reconcile import _parse_numeric

    number = _parse_numeric(item.fact.value)
    value = f"{number:g}" if number is not None else item.fact.statement.lower()[:60]
    return (item.category.value, value)


def select_material_items(
    facts: list[ExtractedFact],
    triage_results: list[TriageResult],
) -> list[MaterialItem]:
    """Material items from usable, current, non-promotional sources, deduplicated."""
    triage_by_id = {t.doc_id: t for t in triage_results}
    items: list[MaterialItem] = []
    seen: set[tuple[str, str]] = set()
    for fact in facts:
        if not _eligible(fact, triage_by_id.get(fact.source_id)):
            continue
        category = categorise(fact)
        if category is None:
            continue
        item = MaterialItem(fact=fact, category=category)
        key = _dedupe_key(item)
        if key in seen:
            continue
        seen.add(key)
        items.append(item)
    items.sort(key=lambda i: _CATEGORY_ORDER.index(i.category))
    return items[:MAX_ITEMS]
