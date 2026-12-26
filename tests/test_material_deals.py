"""Deals and loan covenants are material; last year's comparatives and zeros are not.

Bug: the revenue of an acquired business, a loan covenant and a non-binding term sheet
were extracted but never picked, while prior-year amounts of nothing much were.
Synthetic data.
"""

import pytest
from factories import fact, triage

from research_agent.materiality import MaterialCategory, select_material_items
from research_agent.verify import check_material_items

SOURCES = [triage("S1"), triage("S2", "third_party"), triage("S3", "news")]


def _fact(source, metric, value, unit, statement, period="Q2 FY25", entity="", flag=""):
    f = fact(source, metric, value, unit, period, statement=statement, flag=flag)
    f.entity = entity
    return f


BOUGHT = _fact(
    "S1", "acquisition_cost", "90", "₹ crore", "Orvane Fabrics was acquired for ₹90 crore",
    "April 2024", "Orvane Fabrics",
)  # fmt: skip
CONTRIBUTION = _fact(
    "S1", "revenue", "60", "₹ crore", "Orvane contributed revenue of ₹60 crore",
    entity="Orvane Fabrics",
)  # fmt: skip
COVENANT = _fact(
    "S2", "debt_to_equity_limit", "1.5", "times",
    "Loan agreements require debt to equity of not more than 1.5 times",
)  # fmt: skip
TERM_SHEET = _fact(
    "S1", "exclusivity_period", "45", "days",
    "A non-binding term sheet with Lumora Dyes gives 45 days for due diligence",
    entity="Lumora Dyes",
)  # fmt: skip


def _picked(facts):
    return {i.fact.statement: i.category for i in select_material_items(facts, SOURCES)}


def test_deals_and_covenants_are_picked():
    assert _picked([BOUGHT, CONTRIBUTION, COVENANT, TERM_SHEET]) == {
        BOUGHT.statement: MaterialCategory.ACQUISITION,
        CONTRIBUTION.statement: MaterialCategory.ACQUISITION,
        TERM_SHEET.statement: MaterialCategory.ACQUISITION,
        COVENANT.statement: MaterialCategory.DEBT_COVENANT,
    }


def test_what_the_acquired_business_added_comes_before_its_price():
    items = select_material_items([BOUGHT, TERM_SHEET, CONTRIBUTION], SOURCES)
    assert [i.fact.metric for i in items] == ["revenue", "exclusivity_period", "acquisition_cost"]


@pytest.mark.parametrize(
    "f",
    [
        # A long-held subsidiary: nothing in the pack says it was bought.
        _fact("S1", "revenue", "60", "₹ crore", "Tavi Yarns revenue was ₹60 crore", entity="Tavi"),
        # An unconfirmed press report must not be forced into the brief as a fact.
        _fact("S3", "deal_value", "300", "₹ crore", "The company acquired Lumora for ₹300 crore"),
        _fact(
            "S1",
            "share_capital",
            "12",
            "crore shares",
            "Paid-up capital is 12 crore equity shares of ₹2 each",
        ),
        _fact("S1", "raw_materials", "50", "₹ crore", "Purchase of cotton cost ₹50 crore"),
        _fact("S1", "land", "5", "₹ crore", "Land was bought for ₹5 crore"),
        _fact("S1", "customers", "40", "", "The company acquired 40 new customers"),
        _fact("S1", "default_rate", "0", "%", "There was no default on any loan"),
        _fact("S1", "revenue", "400", "₹ crore", "Revenue was ₹400 crore"),
    ],
)
def test_ordinary_facts_are_not_picked(f):
    assert _picked([f]) == {}


def test_zero_amounts_and_last_years_comparative_are_not_picked():
    def cost(value, period):
        statement = f"One-off restructuring cost was ₹{value} crore in {period}"
        return _fact("S1", "restructuring_cost", value, "₹ crore", statement, period)

    facts = [cost("9", "Q2 FY25"), cost("2", "Q2 FY24"), cost("0", "Q2 FY23")]
    assert list(_picked(facts)) == [facts[0].statement]


def test_last_years_item_stays_when_there_is_none_this_year():
    facts = [
        _fact("S1", "land_sale_gain", "0", "₹ crore", "One-off gain was ₹0 crore in Q2 FY25"),
        _fact("S1", "land_sale_gain", "15", "₹ crore", "One-off gain was ₹15 crore in Q2 FY24",
              "Q2 FY24"),
    ]  # fmt: skip
    assert list(_picked(facts)) == [facts[1].statement]


def test_different_items_from_different_years_both_stay():
    facts = [
        _fact("S1", "related_party_loan", "40", "₹ crore",
              "Loan of ₹40 crore to a promoter firm, Kestrel Realty", "FY24"),
        _fact("S1", "related_party_loan", "20", "₹ crore",
              "Loan of ₹20 crore to a promoter firm, Marlow Foods", "FY25"),
        _fact("S1", "one_off_cost", "3", "₹ crore", "One-off cost was ₹3 crore", "Q2 FY25"),
        _fact("S1", "one_off_cost", "12", "₹ crore", "One-off cost was ₹12 crore", "FY24"),
    ]  # fmt: skip
    assert len(_picked(facts)) == 4


@pytest.mark.parametrize(
    "bear, missing",
    [
        ("Orvane added ₹60 crore of revenue; loans limit debt to equity to 1.5 times", 0),
        ("Orvane added revenue; the loans have a limit", 2),
    ],
)
def test_the_brief_must_give_their_figures(bear, missing):
    items = select_material_items([CONTRIBUTION, COVENANT, BOUGHT], SOURCES)
    items = [i for i in items if i.fact is not BOUGHT]
    brief = f"## 3. Bear case\n- {bear} [S1].\n\n## 4. Open questions\n- None.\n"
    assert len(check_material_items(brief, items)) == missing


@pytest.mark.parametrize(
    "sentence, missing",
    [
        ("The company signed a non-binding term sheet to buy Lumora Dyes", 0),
        ("The company is in a 45-day period", 1),
        ("The company is buying Lumora Dyes", 1),
    ],
)
def test_the_brief_must_say_that_a_deal_is_not_final(sentence, missing):
    items = select_material_items([TERM_SHEET], SOURCES)
    brief = f"## 3. Bear case\n- {sentence} [S1].\n\n## 4. Open questions\n- None.\n"
    assert len(check_material_items(brief, items)) == missing


def test_a_contribution_is_picked_whatever_the_metric_is_called():
    named = CONTRIBUTION.model_copy(update={"metric": "revenue_contribution_orvane"})
    assert named.statement in _picked([BOUGHT, named])
