"""Regression tests from the December 2026 QA pass on reconciliation. Synthetic data."""

import random
from datetime import date

import pytest
from factories import fact, triage

from research_agent.models import FactStatus, FactType
from research_agent.reconcile import (
    _canonical_period,
    _parse_numeric,
    detect_conflicts,
    group_facts_by_metric,
    reconcile,
    run_arithmetic_checks,
)


def _conflicts(facts):
    return detect_conflicts(group_facts_by_metric(facts))


def _preferred(verified):
    return {v.fact.fact_id for v in verified if v.preferred}


# --- facts without figures -------------------------------------------------------------


@pytest.mark.parametrize(
    "one, other",
    [("no renewal clause", "open bids"), ("31 May 2029", "30 June 2031"), ("not covered", "40")],
)
def test_one_document_saying_two_things_is_not_a_conflict(one, other):
    """Bug: two terms of one permit, both called permit_terms, were given as a conflict."""
    facts = [fact("A", "permit_terms", v, unit="", fact_id=v) for v in (one, other)]
    assert _conflicts(facts) == []


def test_two_documents_with_different_words_still_conflict():
    facts = [fact("A", "credit_rating", "AA-", unit=""), fact("B", "credit_rating", "A+", unit="")]
    assert len(_conflicts(facts)) == 1


def test_one_document_with_two_figures_or_a_correction_still_conflicts():
    figures = [fact("A", "revenue", "500"), fact("A", "revenue", "900")]
    corrected = [
        fact("A", "credit_rating", "AA-", unit="", status=FactStatus.SUPERSEDED),
        fact("A", "credit_rating", "A+", unit=""),
    ]
    assert len(_conflicts(figures)) == len(_conflicts(corrected)) == 1


# --- authority -------------------------------------------------------------------------


def test_blog_cannot_correct_an_official_filing():
    facts = [
        fact("A", "revenue", "500", fact_id="A1"),
        fact("B", "revenue", "500", fact_id="B1", status=FactStatus.SUPERSEDED),
        fact("B", "revenue", "900", fact_id="B2"),
    ]
    sources = [
        triage("A"),
        triage("B", "promotional", date(2024, 11, 20), reliability="low", usable="limited"),
    ]
    verified, conflicts, _ = reconcile(facts, sources)
    assert conflicts[0].preferred_fact_id == "A1"
    assert "A1" in _preferred(verified)
    assert "B2" not in _preferred(verified)


def test_low_reliability_source_loses_to_news_whatever_its_class():
    facts = [
        fact("A", "revenue", "500", fact_id="A1"),
        fact("B", "revenue", "900", fact_id="B1"),
    ]
    sources = [
        triage("A", "news"),
        triage("B", "official_filing", date(2024, 11, 20), reliability="low", usable="limited"),
    ]
    _, conflicts, _ = reconcile(facts, sources)
    assert conflicts[0].preferred_fact_id == "A1"


def test_source_that_agrees_with_the_winner_is_not_superseded():
    facts = [
        fact("A", "revenue", "500", fact_id="A1"),
        fact("B", "revenue", "500", fact_id="B1"),
        fact("C", "revenue", "560", fact_id="C1"),
    ]
    verified, _, _ = reconcile(facts, [triage("A"), triage("B", "news"), triage("C", "news")])
    assert _preferred(verified) == {"A1", "B1"}


def test_old_figure_is_not_preferred_when_the_corrected_one_is_missing():
    facts = [
        fact("A", "ebitda", "60", fact_id="A1"),
        fact("B", "ebitda", "60", fact_id="B1", status=FactStatus.SUPERSEDED),
    ]
    verified, _, _ = reconcile(facts, [triage("A"), triage("B", published=date(2024, 11, 9))])
    assert _preferred(verified) == set()


# --- like with like --------------------------------------------------------------------


@pytest.mark.parametrize(
    "a, b",
    [
        (("revenue_growth_yoy", "11.7", "%"), ("revenue_growth_qoq", "7.2", "%")),
        (("revenue_growth_yoy", "11.7", "%"), ("export_sales_percentage", "68", "%")),
        (("revenue_growth_yoy", "11.7", "%"), ("revenue_from_largest_customer", "41", "%")),
        (("revenue", "500", "₹ crore"), ("revenue_previous_year", "450", "₹ crore")),
        (("revenue", "500", "₹ crore"), ("export_sales", "300", "₹ crore")),
        (("revenue", "500", "₹ crore"), ("cost_of_sales", "320", "₹ crore")),
        (("revenue", "500", "₹ crore"), ("revenue_guidance", "600", "₹ crore")),
        (("ebitda_margin", "14", "%"), ("ebit_margin", "9", "%")),
        (("ebitda_margin", "14", "%"), ("ebitda_margin_guidance", "18", "%")),
        (("net_profit_consolidated", "71", "₹ crore"), ("net_profit_standalone", "64", "₹ crore")),
        (
            ("net_profit", "71", "₹ crore"),
            ("net_profit_excluding_exceptional_item", "52", "₹ crore"),
        ),
        (("shares_issued", "42", "lakh shares"), ("shares_issued", "42", "₹ lakh")),
    ],
)
def test_different_measures_are_not_a_conflict(a, b):
    assert _conflicts([fact("A", *a), fact("A", *b)]) == []


@pytest.mark.parametrize(
    "a, b",
    [
        (("revenue_from_operations", "500", "₹ crore"), ("total_revenue", "560", "₹ crore")),
        (("revenue", "5,000", "₹ million"), ("revenue", "560", "₹ crore")),
        (("revenue", "₹500 crore, up 35%", ""), ("revenue", "560", "₹ crore")),
        (("net_profit_growth_yoy", "-12", "%"), ("net_profit_growth_yoy", "12", "%")),
        (("net_profit", "(45)", "₹ crore"), ("net_profit", "45", "₹ crore")),
        (("revenue_growth_yoy", "18 per cent", ""), ("revenue_growth_yoy", "35", "%")),
        (("export_sales", "300", "₹ crore"), ("exports_revenue", "340", "₹ crore")),
    ],
)
def test_real_conflicts_are_found(a, b):
    assert len(_conflicts([fact("A", *a), fact("B", *b)])) == 1


@pytest.mark.parametrize(
    "a, b",
    [
        (("revenue", "5,000", "₹ million"), ("revenue", "500", "₹ crore")),
        (("net_profit", "(45)", "₹ crore"), ("net_profit", "-45", "₹ crore")),
        (("ebitda_margin_contraction", "120", "bps"), ("ebitda_margin_change", "-120", "bps")),
        (("net_profit_consolidated", "71", "₹ crore"), ("net_profit", "71", "₹ crore")),
    ],
)
def test_equal_figures_written_differently_agree(a, b):
    assert _conflicts([fact("A", *a), fact("B", *b)]) == []


@pytest.mark.parametrize(
    "text, number", [("(45)", -45), ("\u201345", -45), ("(up 5%)", 5), ("15\u201317", 15)]
)
def test_accounting_negatives(text, number):
    assert _parse_numeric(text) == number


# --- periods ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, key",
    [
        ("year ended 31 March 2025", "fy25"),
        ("full year FY25", "fy25"),
        ("Financial Year 2024-25", "fy25"),
        ("2024-25", "fy25"),
        ("April-December 2024", "9m fy25"),
        ("April to September 2024", "h1 fy25"),
        ("1 October 2024 to 31 December 2024", "q3 fy25"),
        ("April 2024 - March 2025", "fy25"),
        ("H1FY25", "h1 fy25"),
        ("1H FY25", "h1 fy25"),
        ("2Q FY25", "q2 fy25"),
        ("second quarter of FY25", "q2 fy25"),
        ("Q3 FY\u201925", "q3 fy25"),
        ("quarter ended 31 March 2025", "q4 fy25"),
        ("30/06/2024", "q1 fy25"),
        ("2024-06-30", "q1 fy25"),
        ("as of 31 March 2025", "q4 fy25"),
    ],
)
def test_period_spellings(text, key):
    assert _canonical_period(text) == key


def test_periods_that_must_stay_apart():
    keys = [
        _canonical_period(p)
        for p in ["TTM December 2024", "Q3 FY25", "October 2024", "November 2024", "FY25"]
    ]
    assert len(set(keys)) == len(keys)


def test_annual_and_fourth_quarter_figures_do_not_conflict():
    facts = [
        fact("A", "revenue", "650", period="quarter ended 31 March 2025"),
        fact("A", "revenue", "2,392", period="year ended 31 March 2025"),
    ]
    assert _conflicts(facts) == []


# --- calculations ----------------------------------------------------------------------


def _margin_notes(calcs):
    return [c.statement for c in calcs if c.metric == "ebitda_margin_check"]


def test_calculations_use_the_corrected_figures():
    facts = [
        fact("A", "revenue", "600"),
        fact("A", "ebitda", "96"),
        fact("A", "ebitda_margin", "16.0", "%"),
        fact("B", "ebitda", "96", status=FactStatus.SUPERSEDED, fact_id="B1"),
        fact("B", "ebitda", "84"),
        fact("B", "ebitda_margin", "16.0", "%", status=FactStatus.SUPERSEDED, fact_id="B2"),
        fact("B", "ebitda_margin", "14.0", "%"),
    ]
    _, _, calcs = reconcile(facts, [triage("A"), triage("B", published=date(2024, 11, 9))])
    notes = _margin_notes(calcs)
    assert len(notes) == 1
    assert "14.0%" in notes[0] and "does not match" not in notes[0]


def test_margin_check_explains_a_revenue_conflict():
    facts = [
        fact("A", "revenue", "600"),
        fact("A", "ebitda", "84"),
        fact("A", "ebitda_margin", "14.0", "%"),
        fact("N", "revenue", "700"),
    ]
    _, conflicts, calcs = reconcile(facts, [triage("A"), triage("N", "news")])
    notes = _margin_notes(calcs)
    assert any("matches" in n and "14.0%" in n for n in notes)
    assert any("does not match" in n and "12.0%" in n for n in notes)
    assert "12.0%" in conflicts[0].resolution


def test_margin_check_allows_for_rounded_inputs():
    facts = [
        fact("A", "revenue", "47"),
        fact("A", "ebitda", "6"),
        fact("A", "ebitda_margin", "13.7", "%"),
    ]
    assert "does not match" not in _margin_notes(run_arithmetic_checks(facts))[0]


def _order_book(*rows, sources=None):
    facts = [fact(s, "order_book", v, period=p) for s, v, p in rows]
    ids = sorted({s for s, _, _ in rows})
    sources = sources or [triage(i) for i in ids]
    calcs = reconcile(facts, sources)[2]
    return [(c.metric, c.value) for c in calcs if c.metric.startswith("order_book")]


def test_order_book_growth_is_year_on_year_and_uses_the_preferred_figure():
    rows = [
        ("A", "3,000", "30 September 2024"),
        ("A", "2,400", "30 September 2023"),
        ("N", "3,300", "30 September 2024"),
    ]
    sources = [triage("A"), triage("N", "news")]
    assert _order_book(*rows, sources=sources) == [("order_book_growth_yoy", "25.0%")]


def test_order_book_growth_needs_dates_a_year_apart():
    assert _order_book(("A", "3,000", "Q2 FY25"), ("A", "2,900", "Q1 FY25")) == []
    assert _order_book(("A", "3,000", "Q2 FY25"), ("B", "3,000", "Q2 FY25")) == []


def test_order_book_dates_mix_calendar_and_fiscal_years():
    rows = [("A", "3,000", "31 December 2024"), ("A", "2,000", "Q3 FY24")]
    assert _order_book(*rows) == [("order_book_growth_yoy", "50.0%")]


def test_demand_is_compared_with_the_preferred_and_latest_profit():
    facts = [
        fact("N", "net_profit", "28"),
        fact("A", "net_profit", "70", period="Q2 FY24"),
        fact("A", "net_profit", "80"),
        fact("A", "tax_demand", "20", period="FY21"),
    ]
    _, _, calcs = reconcile(facts, [triage("A"), triage("N", "news")])
    ratios = [c for c in calcs if c.metric.endswith("to_pat_ratio")]
    assert [c.value for c in ratios] == ["25.0%"]
    assert ratios[0].source_id == "A"


# --- state metrics and order -----------------------------------------------------------


@pytest.mark.parametrize("metric", ["installed_capacity", "net_debt", "pledged_shares"])
def test_stale_state_figures_are_historical(metric):
    sources = [triage("A", published=date(2022, 1, 1), stale=True)]
    verified, _, _ = reconcile([fact("A", metric, "30", "%")], sources)
    assert verified[0].is_historical and not verified[0].preferred


def test_fresh_state_figure_beats_a_stale_filing():
    facts = [
        fact("A", "promoter_pledge", "35", "%", period="unspecified", fact_id="A1"),
        fact("B", "promoter_pledge", "4.1", "%", period="unspecified", fact_id="B1"),
    ]
    sources = [
        triage("A", published=date(2022, 1, 1), stale=True),
        triage("B", "official_transcript"),
    ]
    verified, _, _ = reconcile(facts, sources)
    assert _preferred(verified) == {"B1"}


def test_result_does_not_depend_on_fact_order():
    facts = [
        fact("A", "revenue", "500"),
        fact("N", "revenue", "560"),
        fact("A", "ebitda", "70"),
        fact("A", "ebitda_margin", "14", "%"),
        fact("A", "revenue_growth_yoy", "11.7", "%"),
        fact("A", "revenue_growth_qoq", "7.2", "%"),
        fact("A", "net_profit", "40"),
        fact("N", "net_profit", "44", fact_type=FactType.THIRD_PARTY_REPORT),
    ]
    sources = [triage("A"), triage("N", "news")]
    outcomes = set()
    rng = random.Random(1)
    for _ in range(30):
        rng.shuffle(facts)
        verified, _, calcs = reconcile(facts, sources)
        outcomes.add((frozenset(_preferred(verified)), frozenset(c.statement for c in calcs)))
    assert len(outcomes) == 1
