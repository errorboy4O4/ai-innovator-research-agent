"""Prices and rates per unit: "₹7,350 per gram", "₹48/litre", "₹2.5 lakh a tonne".

Bug: only "per share" was read in running text, so a correct price per gram in the brief
was reported as not in the facts. Synthetic data.
"""

import pytest
from factories import fact, triage

from research_agent.figures import figures_in, quantity
from research_agent.models import VerifiedFact
from research_agent.reconcile import reconcile
from research_agent.verify import check_figures


def _issues(line, value, unit, quote="no figure here"):
    f = fact("S1", "average_price", value, unit, quote=quote)
    brief = f"## 1. Snapshot\n- The average price was {line} [S1]."
    return check_figures(brief, [VerifiedFact(fact=f, preferred=True)], [])


@pytest.mark.parametrize(
    "shown, value, unit",
    [
        ("₹7,350 per gram", "7,350", "₹ per gram"),
        ("₹7,350 per gram", "₹7,350 per gram", ""),
        ("₹7,350 per gram", "₹7,350", "per gram"),
        ("₹7,350 per gram", "7,350", "per gram"),
        ("₹7,350 per gram", "7,350", "Rs/gm"),
        ("₹7,350/gram", "7,350", "₹ per gram"),
        ("₹7,350 / gram", "7,350", "₹ per gram"),
        ("Rs. 7,350/- per gram", "7,350", "₹ per gram"),
        ("₹7,350 a gram", "7,350", "₹ per gram"),
        ("₹7,350 per g", "7,350", "₹ per gram"),
        ("₹7,350", "7,350", "₹ per gram"),  # the unit may be given elsewhere in the sentence
        ("₹7,350 per gram", "7,350", "₹"),
        ("₹73,500 per 10 grams", "73,500", "₹ per 10 grams"),
        ("₹415 per kg", "415", "₹/kg"),
        ("₹415 per kilogram", "415", "INR per kg"),
        ("₹2.5 lakh per tonne", "2.5", "₹ lakh per tonne"),
        ("₹2.5 lakh per tonne", "2,50,000", "₹ per tonne"),
        ("₹2,50,000 per MT", "2.5", "₹ lakh per tonne"),
        ("₹48 a litre", "48", "₹ per litre"),
        ("₹48/litre", "48", "₹ per liter"),
        ("₹6.2 per kWh", "6.2", "₹/kWh"),
        ("₹8,400 per sq. ft.", "8,400", "₹ per square foot"),
        ("₹3.4 crore per MW", "3.4", "₹ crore/MW"),
        ("₹640 per customer", "640", "₹ per customer"),
        ("₹640 per outlet", "640", "₹ per store"),  # two names for one thing
        ("₹31,000 per day", "31,000", "₹ per occupied bed per day"),
        ("₹31,000 per bed", "31,000", "₹ per day"),  # a rate may have both
        ("₹1,240 crore a year", "1,240", "₹ crore"),
        ("₹18.6 per share", "18.6", "₹ per equity share"),
        ("$75 per barrel", "75", "US$/bbl"),
        ("450 tonnes per day", "450", "tonnes per day"),
        ("₹400 to ₹415 per kg", "400 to 415", "₹ per kg"),
    ],
)
def test_right_price_per_unit_is_accepted(shown, value, unit):
    quote = f"between {value} {unit}"
    assert _issues(shown, value, unit, quote if " to " in value else "no figure") == []


@pytest.mark.parametrize(
    "shown, value, unit",
    [
        ("₹7,530 per gram", "7,350", "₹ per gram"),  # wrong price
        ("₹7,530/gram", "7,350", "₹ per gram"),
        ("₹7,530", "7,350", "₹ per gram"),
        ("₹7,350.5 per gram", "7,350", "₹ per gram"),  # more exact than the source
        ("₹425 per kg", "415", "₹/kg"),
        ("₹2.6 lakh per tonne", "2.5", "₹ lakh per tonne"),
        ("₹18.9 per share", "18.6", "₹ per share"),
        ("₹7,350 lakh per gram", "7,350", "₹ per gram"),
    ],
)
def test_wrong_price_per_unit_is_reported(shown, value, unit):
    issues = _issues(shown, value, unit)
    assert issues and all("not in the facts" in i for i in issues)


def test_report_names_the_price_with_its_unit():
    assert "Figure ₹7,530 per gram is" in _issues("₹7,530 per gram", "7,350", "₹ per gram")[0]


def test_wrong_unit_is_reported_when_only_the_quote_has_the_price():
    args = ("price rise", "", "realisation was ₹7,350 per gram")
    assert _issues("₹7,350 per gram", *args) == []
    assert len(_issues("₹7,350 per kg", *args)) == 1


@pytest.mark.parametrize(
    "text",
    [
        "₹500 crore a year ago",
        "₹500 crore a quarter earlier",
        "₹500 crore per the annual report",
        "₹500 crore a strong result",
    ],
)
def test_words_after_an_amount_are_not_a_unit(text):
    assert [f.quantity.kind for f in figures_in(text)] == ["inr"]


def test_number_in_the_unit_is_not_a_figure_of_its_own():
    assert len(figures_in("₹73,500 per 10 grams")) == 1


@pytest.mark.parametrize(
    "value, kind, amount",
    [
        ("₹73,500 per 10 grams", "inr per 10 gram", 73500),
        ("₹73,500/10 gm", "inr per 10 gram", 73500),
        ("₹2.5 lakh/tonne (₹2.1 lakh)", "inr per tonne", 250000),
        ("₹500/-", "inr", 500e-7),
    ],
)
def test_unit_written_in_the_value_is_read(value, kind, amount):
    q = quantity(value)
    assert (q.kind, q.value) == (kind, pytest.approx(amount))


def test_slash_between_two_numbers_is_not_a_unit():
    assert [f.quantity.kind for f in figures_in("₹600/650 crore")] == ["inr", "inr"]
    assert " per " not in quantity("₹600/650 crore").kind


def test_unit_may_start_a_new_line():
    assert [f.quantity.kind for f in figures_in("₹85 a\nkg")] == ["inr per kg"]


def test_count_without_a_unit_stays_a_plain_count():
    (figure,) = figures_in("12 per store")
    assert not figure.has_unit


@pytest.mark.parametrize("unit", ["₹/gram", "Rs per gm", "INR per gram", "₹ per g"])
def test_one_price_written_two_ways_is_compared(unit):
    facts = [
        fact("S1", "average_price", "7,350", "₹ per gram"),
        fact("S2", "average_price", "7,900", unit),
    ]
    assert quantity("7,900", unit).kind == quantity("7,350", "₹ per gram").kind
    assert len(reconcile(facts, [triage("S1"), triage("S2")])[1]) == 1


# --- a bare number is in its fact's unit ---

ROW = "Average price (₹ per gram) | 7,350 | 6,100"


def _row_issues(line):
    facts = [
        fact("S1", "average_price", "7,350", "₹ per gram", quote=ROW),
        fact("S1", "average_price", "6,100", "₹ per gram", "Q2 FY24", quote=f"| {ROW} |"),
    ]
    brief = f"## 1. Snapshot\n- The average price was {line} [S1]."
    return check_figures(brief, [VerifiedFact(fact=f, preferred=True) for f in facts], [])


@pytest.mark.parametrize("line", ["₹7,350 per gram against ₹6,100", "₹7,350/gm", "7,350"])
def test_prices_from_one_table_row_are_accepted(line):
    assert _row_issues(line) == []


@pytest.mark.parametrize(
    "shown, value, unit",
    [
        ("₹7,350 per kg", "7,350", "₹ per gram"),
        ("₹7,350/kg", "7,350", "₹ per gram"),
        ("₹7,350 a tonne", "7,350", "₹ per gram"),
        ("₹7,350 per gram", "7,350", "₹ per 10 grams"),
        ("₹7,350 per share", "7,350", "₹ per gram"),
        ("₹31,000 per month", "31,000", "₹ per day"),
        ("₹7,350 crore", "7,350", "₹ per gram"),  # wrong scale
        ("₹2.5 per tonne", "2.5", "₹ lakh per tonne"),
        ("$7,350 per gram", "7,350", "₹ per gram"),  # wrong currency
        ("₹400 to ₹415 per kg", "400 to 415", "₹ per litre"),
    ],
)
def test_right_number_in_a_wrong_unit_is_reported(shown, value, unit):
    issues = _issues(shown, value, unit)
    assert issues and all("not in the facts" in i for i in issues)


@pytest.mark.parametrize("line", ["₹7,350 per kg", "₹6,100 per kg", "₹7,350 crore", "6,100 tonnes"])
def test_wrong_unit_is_reported_for_a_number_in_a_table_row(line):
    assert len(_row_issues(line)) == 1


def test_other_number_in_a_table_row_is_still_accepted():
    f = fact("S1", "revenue", "1,000", quote="Revenue | 1,000 | 880")
    brief = "## 1. Snapshot\n- Revenue was ₹1,000 crore against ₹880 crore [S1]."
    assert check_figures(brief, [VerifiedFact(fact=f, preferred=True)], []) == []
