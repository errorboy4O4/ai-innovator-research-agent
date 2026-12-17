"""Regression tests: reconciliation must compare like with like.

Bug: values in different units (bps vs %, lakh vs crore), growth rates vs absolute
figures, and periods of different spans were grouped and flagged as conflicts, while
the same quarter written without a year was never matched. All data is synthetic.
"""

from datetime import date

from research_agent.models import ExtractedFact, FactType
from research_agent.reconcile import (
    _canonical_period,
    detect_conflicts,
    group_facts_by_metric,
    run_arithmetic_checks,
)


def _f(source_id, metric, value, unit, period, n=1):
    return ExtractedFact(
        fact_id=f"{source_id}_{metric}_{n}",
        source_id=source_id,
        metric=metric,
        value=value,
        unit=unit,
        period=period,
        fact_type=FactType.REPORTED_FIGURE,
        statement=f"{metric} {value} {unit}",
        quote=f"{metric} {value}",
    )


def _conflicts(facts, published=None):
    return detect_conflicts(group_facts_by_metric(facts, published))


def test_growth_rate_is_not_compared_with_absolute_value():
    facts = [
        _f("A", "revenue_from_operations", "500", "₹ crore", "Q2 FY25"),
        _f("A", "revenue_yoy_growth", "+12.0", "%", "Q2 FY25"),
        _f("A", "net_profit", "40", "₹ crore", "Q2 FY25"),
        _f("A", "net_profit_growth", "9", "%", "Q2 FY25"),
    ]
    assert _conflicts(facts) == []


def test_bps_change_is_not_compared_with_margin_level():
    facts = [
        _f("A", "operating_margin", "9.5", "%", "Q2 FY25"),
        _f("A", "operating_margin_contraction", "120", "bps", "Q2 FY25"),
        _f("B", "ebitda_margin_yoy_change", "-120", "bps", "Q2 FY25"),
        _f("C", "margin_decline", "1.2", "percentage points", "Q2 FY25"),
    ]
    assert _conflicts(facts) == []


def test_lakh_and_crore_are_normalised_before_comparing():
    same = [
        _f("A", "pat", "4,250", "₹ lakh", "FY24"),
        _f("B", "profit_after_tax", "42.5", "₹ crore", "FY24"),
    ]
    assert _conflicts(same) == []
    different = [
        _f("A", "pat", "4,250", "₹ lakh", "FY24"),
        _f("B", "profit_after_tax", "50", "₹ crore", "FY24"),
    ]
    assert len(_conflicts(different)) == 1


def test_rounded_figure_is_not_a_conflict():
    facts = [
        _f("A", "net_profit_growth", "about 7", "%", "Q2 FY25"),
        _f("B", "profit_after_tax_yoy_growth", "+6.8", "%", "Q2 FY25"),
    ]
    assert _conflicts(facts) == []


def test_real_conflict_is_still_detected():
    facts = [
        _f("A", "revenue", "700", "₹ crore", "Q1 FY26"),
        _f("B", "revenue", "770", "₹ crore", "Q1 FY26"),
    ]
    assert len(_conflicts(facts)) == 1


def test_period_without_year_is_resolved_from_publication_date():
    assert _canonical_period("April–June quarter", date(2025, 8, 5)) == "q1 fy26"
    assert _canonical_period("quarter ended June", date(2025, 8, 5)) == "q1 fy26"
    assert _canonical_period("Q3", date(2025, 2, 10)) == "q3 fy25"
    # A Q3 report published in December can only be about the previous December.
    assert _canonical_period("Q3", date(2025, 12, 20)) == "q3 fy25"


def test_yearless_quarter_is_grouped_with_labelled_quarter():
    facts = [
        _f("A", "revenue", "700", "₹ crore", "April–June quarter"),
        _f("B", "revenue", "770", "₹ crore", "Q1 FY26"),
    ]
    published = {"A": date(2025, 8, 5), "B": date(2025, 8, 3)}
    conflicts = _conflicts(facts, published)
    assert len(conflicts) == 1
    assert conflicts[0][1] == "q1 fy26"


def test_period_span_is_kept():
    assert _canonical_period("9M FY25") == "9m fy25"
    assert _canonical_period("nine months ended 31 December 2024") == "9m fy25"
    assert _canonical_period("H1 FY25") == "h1 fy25"
    assert _canonical_period("half year ended 30 September 2024") == "h1 fy25"
    assert _canonical_period("FY25") == "fy25"
    facts = [
        _f("A", "profit_after_tax", "120", "₹ crore", "9M FY25"),
        _f("B", "pat", "8,000", "₹ lakh", "H1 FY25"),
        _f("C", "pat", "150", "₹ crore", "FY25"),
    ]
    assert _conflicts(facts) == []


def test_margin_check_pairs_yearless_revenue_with_labelled_ebitda():
    facts = [
        _f("A", "revenue", "700", "₹ crore", "April–June quarter"),
        _f("B", "ebitda", "70", "₹ crore", "Q1 FY26"),
    ]
    published = {"A": date(2025, 8, 5), "B": date(2025, 8, 3)}
    calcs = run_arithmetic_checks(facts, published)
    margins = [c for c in calcs if c.metric == "ebitda_margin_check"]
    assert len(margins) == 1
    assert margins[0].value == "10.0%"
