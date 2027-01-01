"""Small builders for synthetic test data."""

from __future__ import annotations

from datetime import date

from research_agent.models import (
    Document,
    ExtractedFact,
    FactStatus,
    FactType,
    Reliability,
    SanitisedDocument,
    SourceClass,
    TriageResult,
    Usability,
)
from research_agent.sanitize import sanitise_document


def fact(
    source_id: str,
    metric: str,
    value: str,
    unit: str = "₹ crore",
    period: str = "Q2 FY25",
    statement: str = "",
    quote: str = "",
    fact_id: str = "",
    status: FactStatus = FactStatus.CURRENT,
    fact_type: FactType = FactType.REPORTED_FIGURE,
    flag: str = "",
    entity: str = "",
) -> ExtractedFact:
    return ExtractedFact(
        fact_id=fact_id or f"{source_id}_{metric}_{value}_{period}",
        source_id=source_id,
        metric=metric,
        value=value,
        unit=unit,
        period=period,
        fact_type=fact_type,
        statement=statement or f"{metric.replace('_', ' ')}: {value} {unit}",
        quote=quote or f"{metric} {value}",
        status=status,
        flag=flag,
        entity=entity,
    )


def triage(
    doc_id: str,
    source_class: str = "official_filing",
    published: date = date(2024, 11, 5),
    reliability: str = "high",
    usable: str = "full",
    stale: bool = False,
) -> TriageResult:
    return TriageResult(
        doc_id=doc_id,
        entity_match=usable != "excluded",
        entity_note="",
        source_class=SourceClass(source_class),
        reliability=Reliability(reliability),
        is_stale=stale,
        usable=Usability(usable),
        reason="",
        published=published,
    )


def document(
    body: str,
    doc_id: str = "S1",
    source: str = "Test Source",
    doc_type: str = "official exchange filing",
    published: date = date(2024, 11, 5),
    age_days: int = 10,
) -> Document:
    return Document(
        id=doc_id,
        filename=f"{doc_id}.md",
        source=source,
        url="https://example.com",
        published=published,
        doc_type=doc_type,
        body=body,
        age_days=age_days,
    )


def clean_document(body: str, **kwargs) -> SanitisedDocument:
    return sanitise_document(document(body, **kwargs))
