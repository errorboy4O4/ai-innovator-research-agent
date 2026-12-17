"""Regression tests: a correction filing's restated figure must win.

Bug: a correction filing quoted both the old and the corrected figure; both came from
the same (latest, top-tier) document, tied on every preference key, and the first one
listed (the old figure) won. All data is synthetic.
"""

from datetime import date

from research_agent.extract import _parse_facts
from research_agent.models import (
    ExtractedFact,
    FactStatus,
    FactType,
    Reliability,
    SourceClass,
    TriageResult,
    Usability,
)
from research_agent.reconcile import reconcile


def _f(fact_id, source_id, value, status=FactStatus.CURRENT, metric="ebitda"):
    return ExtractedFact(
        fact_id=fact_id,
        source_id=source_id,
        metric=metric,
        value=value,
        unit="₹ crore",
        period="Q2 FY25",
        fact_type=FactType.REPORTED_FIGURE,
        statement=f"{metric} {value}",
        quote=f"{metric} {value}",
        status=status,
    )


def _t(doc_id, published, source_class=SourceClass.OFFICIAL_FILING):
    return TriageResult(
        doc_id=doc_id,
        entity_match=True,
        entity_note="",
        source_class=source_class,
        reliability=Reliability.HIGH,
        usable=Usability.FULL,
        reason="",
        published=published,
    )


TRIAGE = [_t("PR", date(2024, 11, 5)), _t("CORR", date(2024, 11, 8))]


def _preferred_values(verified):
    return {vf.fact.fact_id: vf.preferred for vf in verified}


def test_corrected_value_wins_when_old_value_is_listed_first():
    facts = [
        _f("PR_1", "PR", "60"),
        _f("CORR_1", "CORR", "60", FactStatus.SUPERSEDED),
        _f("CORR_2", "CORR", "52"),
    ]
    verified, conflicts, _ = reconcile(facts, TRIAGE)
    assert len(conflicts) == 1
    assert conflicts[0].preferred_fact_id == "CORR_2"
    preferred = _preferred_values(verified)
    assert preferred == {"PR_1": False, "CORR_1": False, "CORR_2": True}


def test_old_value_in_earlier_filing_is_superseded_by_the_correction():
    facts = [
        _f("CORR_2", "CORR", "52"),
        _f("CORR_1", "CORR", "60", FactStatus.SUPERSEDED),
        _f("PR_1", "PR", "60"),
    ]
    verified, conflicts, _ = reconcile(facts, TRIAGE)
    assert conflicts[0].preferred_fact_id == "CORR_2"
    assert (
        "restat" in conflicts[0].resolution.lower() or "correct" in conflicts[0].resolution.lower()
    )
    by_id = {vf.fact.fact_id: vf for vf in verified}
    assert by_id["PR_1"].superseded_by == "CORR_2"


def test_superseded_fact_is_never_preferred_even_alone():
    facts = [_f("CORR_1", "CORR", "60", FactStatus.SUPERSEDED)]
    verified, _, _ = reconcile(facts, TRIAGE)
    assert verified[0].preferred is False


def test_extraction_reads_status_field():
    data = {
        "facts": [
            {
                "metric": "ebitda",
                "value": "60",
                "unit": "₹ crore",
                "period": "Q2 FY25",
                "fact_type": "reported_figure",
                "statement": "old",
                "quote": "60",
                "status": "superseded",
            },
            {
                "metric": "ebitda",
                "value": "52",
                "unit": "₹ crore",
                "period": "Q2 FY25",
                "fact_type": "reported_figure",
                "statement": "new",
                "quote": "52",
            },
        ]
    }
    facts = _parse_facts("CORR", data)
    assert [f.status for f in facts] == [FactStatus.SUPERSEDED, FactStatus.CURRENT]
