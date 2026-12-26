"""Tests for reading figures, periods and metric names: unlike things must stay apart."""

import pytest
from factories import clean_document, fact, triage

from research_agent import extract
from research_agent.figures import display, figures_in, quantity
from research_agent.materiality import MaterialCategory, categorise
from research_agent.metrics import is_state_metric, metric_key, signed_quantity
from research_agent.periods import canonical_period
from research_agent.reconcile import reconcile


def _conflicts(*facts, **classes):
    ids = dict.fromkeys(f.source_id for f in facts)
    results = [triage(i, classes.get(i, "official_filing")) for i in ids]
    return reconcile(list(facts), results)


# --- metric names ---


@pytest.mark.parametrize(
    "name",
    ["cement_revenue", "deferred_revenue", "asset_sales", "related_party_sales",
     "power_transmission_revenue", "revenue_per_employee"],
)  # fmt: skip
def test_part_of_revenue_is_not_total_revenue(name):
    facts = [fact("S1", "revenue", "2310"), fact("S1", name, "500")]
    verified, conflicts, _ = _conflicts(*facts)
    assert conflicts == []
    assert all(v.preferred for v in verified)


@pytest.mark.parametrize(
    "name",
    ["revenue_from_operations", "total_revenue", "net_sales", "Q2 FY25 revenue",
     "consolidated_revenue", "quarterly_revenue", "reported_revenue", "turnover"],
)  # fmt: skip
def test_other_names_for_total_revenue_are_compared(name):
    _, conflicts, _ = _conflicts(fact("S1", "revenue", "2310"), fact("S2", name, "500"))
    assert len(conflicts) == 1


@pytest.mark.parametrize(
    "a, b",
    [
        ("net_interest_margin", "net_profit_margin"),
        ("operating_margin", "ebitda_margin"),
        ("contribution_margin", "ebitda_margin"),
        ("net_debt_to_ebitda", "ebitda"),
    ],
)
def test_different_ratios_are_not_compared(a, b):
    assert metric_key(fact("S1", a, "4.1", "%")) != metric_key(fact("S1", b, "24", "%"))


def test_state_metrics_match_whole_words():
    assert not is_state_metric("operating_cash_flow")
    assert is_state_metric("credit_rating")
    assert is_state_metric("debt")
    assert is_state_metric(metric_key(fact("S1", "net_debt_to_ebitda", "1.2", "x")))


def test_equal_sources_prefer_the_first_fact_listed():
    facts = [
        fact("S1", "revenue", "500", fact_id="S1_F10"),
        fact("S1", "revenue", "2310", fact_id="S1_F2"),
    ]
    assert _conflicts(*facts)[1][0].preferred_fact_id == "S1_F2"


@pytest.mark.parametrize(
    "statement, value",
    [
        ("Margin was 120 bps better, helped by lower input costs", 1.2),
        ("Margin was down 120 bps as input costs rose", -1.2),
        ("Margin improved 120 bps despite higher input costs", 1.2),
    ],
)
def test_direction_comes_from_the_words_about_the_figure(statement, value):
    f = fact("S1", "ebitda_margin_change", "120", "bps", statement=statement)
    assert signed_quantity(f)[0].value == pytest.approx(value)


def test_eps_written_three_ways_is_one_measure():
    facts = [
        fact("S1", "eps", "12.5", "₹ per share"),
        fact("S2", "eps", "14.0", "₹"),
        fact("S3", "eps", "12.5", "per share"),
    ]
    _, conflicts, _ = _conflicts(*facts)
    assert [len(c.facts) for c in conflicts] == [3]


# --- extraction checks ---


def _kept(monkeypatch, value, unit, quote, metric="profit_after_tax", statement=""):
    reply = [
        {"metric": metric, "value": value, "unit": unit, "quote": quote, "statement": statement}
    ]
    monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: reply)
    return bool(extract.extract_facts(clean_document(quote), triage("S1"))[0])


@pytest.mark.parametrize(
    "value, unit, quote",
    [
        ("71", "₹ crore", "Profit/(Loss) after tax | (71) | 64"),
        ("₹71 crore", "", "PAT was -₹71 crore in the quarter"),
        ("71", "₹ crore", "PAT | (₹71) | 64"),
        ("8.2", "%", "EBITDA margin | (8.2%) | 4.0%"),
        ("71", "₹ crore", "PAT was -Rs 71 crore"),
    ],
)
def test_a_loss_is_never_kept_as_a_profit(monkeypatch, value, unit, quote):
    assert not _kept(monkeypatch, value, unit, quote)


@pytest.mark.parametrize(
    "value, unit, quote, metric, statement",
    [
        ("-71", "₹ crore", "Profit/(Loss) after tax | (71) | 64", "profit_after_tax", ""),
        ("71", "₹ crore", "Net loss | (71)", "net_loss", "Net loss of ₹71 crore"),
        ("64", "₹ crore", "Profit/(Loss) after tax | (71) | 64", "profit_after_tax", ""),
        ("21", "%", "Exports were a fifth of revenue (21%)", "export_share", ""),
        ("120", "bps", "Margin change | (120) bps", "margin_change", "Margin fell 120 bps"),
    ],
)
def test_true_signs_are_kept(monkeypatch, value, unit, quote, metric, statement):
    assert _kept(monkeypatch, value, unit, quote, metric, statement)


@pytest.mark.parametrize(
    "value, unit, quote",
    [
        ("Rs.982 crore", "", "Revenue was Rs.892 crore"),
        ("Rs982", "crore", "Revenue was Rs892 crore"),
        ("1950", "₹ crore", "Revenue was ₹1,850 crore"),
        ("1.2", "₹ crore", "Revenue was ₹1.2 lakh crore"),
        ("892", "₹ crore", "Revenue was ₹892 mn"),
        ("120", "%", "Margin fell by 120 bps"),
        ("45", "₹ crore", "Deposit of ₹45 lakh and revenue of ₹90 crore"),
    ],
)
def test_wrong_figure_or_scale_is_dropped(monkeypatch, value, unit, quote):
    assert not _kept(monkeypatch, value, unit, quote, "revenue")


@pytest.mark.parametrize(
    "value, unit, quote",
    [
        ("500", "₹ crore", "Capex of ₹500 cr for a 2 million tonne plant"),
        ("Rs.892 crore", "", "Revenue was Rs.892 crore"),
        ("1.2", "₹ lakh crore", "Revenue was ₹1.2 lakh crore"),
        ("1,850", "₹ crore", "Revenue was ₹1,850 crore"),
        ("2", "percentage points", "Margin fell by 2%"),
        ("2029", "", "The term ends in 2029"),
    ],
)
def test_right_figure_and_scale_is_kept(monkeypatch, value, unit, quote):
    assert _kept(monkeypatch, value, unit, quote, "revenue")


# --- periods ---


@pytest.mark.parametrize(
    "text, key",
    [
        ("2nd quarter FY25", "q2 fy25"),
        ("second-quarter FY25", "q2 fy25"),
        ("3rd Qtr FY25", "q3 fy25"),
        ("Q 2 FY25", "q2 fy25"),
        ("Quarter 2 FY25", "q2 fy25"),
        ("1st half FY25", "h1 fy25"),
        ("first-half FY25", "h1 fy25"),
        ("quarter 1 July to 30 September 2024", "q2 fy25"),
    ],
)
def test_ordinal_and_hyphenated_periods(text, key):
    assert canonical_period(text) == key


@pytest.mark.parametrize("text", ["FY22-FY25", "FY24-FY25", "FY22 to FY25", "a quarter of FY25"])
def test_unclear_periods_are_not_read_as_one_year(text):
    assert canonical_period(text) == text.lower()


# --- figures ---


@pytest.mark.parametrize(
    "value, unit, shown",
    [
        ("₹2,310", "₹ crore", "₹2,310 crore"),
        ("₹2,310 crore", "₹ crore", "₹2,310 crore"),
        ("2,310", "₹ crore", "₹2,310 crore"),
        ("₹952", "₹", "₹952"),
        ("₹952", "₹ per share", "₹952 per share"),
        ("14%", "%", "14%"),
    ],
)
def test_display_keeps_the_scale(value, unit, shown):
    assert display(value, unit) == shown


@pytest.mark.parametrize(
    "value, unit", [("$275 million", ""), ("$275", "million"), ("USD 275 million", "")]
)
def test_dollars_are_not_rupees(value, unit):
    assert quantity(value, unit) == quantity("275", "$ million")
    assert quantity(value, unit).kind == "usd"


@pytest.mark.parametrize(
    "text, kind, value",
    [
        ("sales of US$45 million", "usd", 45e6),
        ("sales of USD 45 million", "usd", 45e6),
        ("sales of Rs2,310 crore", "inr", 2310),
        ("sales of Rs850 crore", "inr", 850),
        ("sales of INR 850 crore", "inr", 850),
        ("EBITDA margin in FY25 – 14%", "pct", 14),
        ("Revenue in FY25 - 892 crore", "inr", 892),
        ("Revenue in FY2024-25 was ₹892 crore", "inr", 892),
    ],
)
def test_figures_in_text(text, kind, value):
    assert [(f.quantity.kind, f.quantity.value) for f in figures_in(text)] == [
        (kind, pytest.approx(value))
    ]


# --- material items ---


@pytest.mark.parametrize(
    "statement, category",
    [
        ("GST rate cut has boosted demand for tractors", None),
        ("The GST cut lifted demand", None),
        ("Received a GST demand of ₹12 crore", MaterialCategory.CONTINGENT_LIABILITY),
        ("Income tax department issued a tax demand", MaterialCategory.CONTINGENT_LIABILITY),
        (
            "The auditor gave an unmodified opinion with an emphasis of matter on going concern",
            MaterialCategory.AUDITOR_EVENT,
        ),
        ("The auditors gave an unmodified opinion on the results", None),
        (
            "Profit before exceptional items was ₹90 crore; an exceptional loss of ₹45 crore",
            MaterialCategory.ONE_OFF_ITEM,
        ),
        ("Profit before exceptional items was ₹90 crore", None),
    ],
)
def test_material_items_are_found_beside_routine_phrases(statement, category):
    assert categorise(fact("S1", "note", "1", statement=statement)) == category
