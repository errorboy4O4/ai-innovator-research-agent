"""A price per gram, per day or per tonne must match however the brief writes it.

Bug: "₹7,450 per gram" was called "not in the facts" although the table gave it, because
the unit of the fact, "₹ per gram", was compared with plain rupees. Synthetic data.
"""

import pytest
from factories import fact

from research_agent.figures import figures_in, quantity
from research_agent.models import VerifiedFact
from research_agent.verify import check_figures, states


def _issues(line, value, unit, quote="See the operating data"):
    # The quote has no number, so that only the value and its unit can match.
    f = fact("S1", "average_realisation", value, unit=unit)
    f.quote = quote
    brief = f"## 1. Snapshot\n\n## 2. Bull case\n- It was {line} [S1].\n\n## 3. Bear case\n"
    return check_figures(brief, [VerifiedFact(fact=f, preferred=True)], [])


@pytest.mark.parametrize(
    ("line", "value", "unit"),
    [
        ("₹7,450 per gram", "7,450", "₹ per gram"),
        ("₹7,450/gram", "7,450", "₹ per gram"),
        ("₹7,450 a gram", "7,450", "₹/gram"),
        ("₹7,450 per gm", "7,450", "Rs per gram"),
        ("Rs 7,450 per gram", "7,450", "INR per gram"),
        ("₹7,450", "7,450", "₹ per gram"),
        ("7,450 per gram", "7,450", "₹ per gram"),
        ("₹74,500 per 10 grams", "74,500", "₹ per 10 grams"),
        ("₹6.25 per litre", "6.25", "₹ per litre"),
        ("₹41,300 per day", "41,300", "₹ per occupied bed per day"),
        ("₹5.2 crore per MW", "5.2", "₹ crore per MW"),
        ("$82 per barrel", "82", "$ per barrel"),
        ("$1.2 per share", "1.2", "$ per share"),
        ("$1.2", "1.2", "$ per share"),
        ("1,250 tonnes per day", "1,250", "tonnes per day"),
    ],
)
def test_figure_with_its_unit_is_accepted(line, value, unit):
    assert _issues(line, value, unit) == []


@pytest.mark.parametrize(
    ("line", "value", "unit"),
    [
        ("₹7,540 per gram", "7,450", "₹ per gram"),
        ("₹7,450 crore", "7,450", "₹ per gram"),
        ("$7,450 per gram", "7,450", "₹ per gram"),
        ("7,450 tonnes", "7,450", "₹ per gram"),
        ("₹7,450 per share", "7,450", "₹ per gram"),
        ("₹6.26 per litre", "6.25", "₹ per litre"),
        ("₹5.2 lakh per MW", "5.2", "₹ crore per MW"),
        ("₹7,450 per kg", "7,450", "₹ per gram"),
        ("₹7,450 per 10 grams", "7,450", "₹ per gram"),
        ("₹74,500 per gram", "74,500", "₹ per 10 grams"),
        ("1,250 tonnes per month", "1,250", "tonnes per day"),
    ],
)
def test_wrong_figure_or_unit_does_not_match(line, value, unit):
    assert not states(figures_in(line)[0], quantity(value, unit))


@pytest.mark.parametrize("line", ["₹7,540 per gram", "₹7,450 per kg", "₹7,450 per 10 grams"])
def test_wrong_price_is_reported(line):
    assert len(_issues(line, "7,450", "₹ per gram")) == 1


def test_table_row_as_the_quote():
    row = "Average realisation (₹ per gram) | 7,450 | 6,100"
    assert _issues("₹7,450 per gram", "7,450", "₹ per gram", row) == []
    assert len(_issues("₹7,540 per gram", "7,450", "₹ per gram", row)) == 1


def test_slash_in_a_name_is_not_a_unit():
    assert not states(figures_in("₹45 crore")[0], quantity("45", "M/s. Dhruvan"))
