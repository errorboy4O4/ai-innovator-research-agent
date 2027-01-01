"""What the brief must mention: rights and debts that end soon, another owner's share of the
profit, and one entry rather than five for one deal. Synthetic data."""

import pytest
from factories import fact, triage

from research_agent.materiality import MaterialCategory, find_material_items
from research_agent.verify import check_material_items


def _items(*facts):
    """Material items. The documents are dated 5 November 2024."""
    sources = dict.fromkeys(f.source_id for f in facts)
    return find_material_items(list(facts), [triage(s) for s in sources])[0]


def _ending(metric, value, statement, **more):
    return fact("S1", metric, value, "", statement=statement, **more)


LEASE = _ending("lease_end_date", "30 June 2026", "The Hosur lease ends on 30 June 2026")


@pytest.mark.parametrize(
    "item",
    [
        LEASE,
        _ending("duty_relief", "31 March 2025", "The duty relief runs to 31 March 2025"),
        _ending("notes_due", "9 March 2025", "The Series K notes fall due on 9 March 2025"),
        _ending("licence", "December 2025", "The brand licence expires in December 2025"),
        fact(
            "S1",
            "locked_in_shares",
            "40,00,000",
            "shares",
            statement="Shares under lock-in for the fund were 40,00,000 up to 1 January 2025",
        ),
    ],
)
def test_right_or_debt_that_ends_soon_is_an_item(item):
    (found,) = _items(item)
    assert found.category == MaterialCategory.ENDING


@pytest.mark.parametrize(
    "item",
    [
        _ending("lease_end_date", "31 March 2061", "The Baddi lease ends on 31 March 2061"),
        _ending("lease_end_date", "31 March 2023", "The old lease ran to 31 March 2023"),
        _ending("lease_cost", "40", "Lease cost for the year ending 31 March 2025 is ₹40 crore"),
        _ending(
            "agreement_date", "3 January 2025", "The agreement is to be signed on 3 January 2025"
        ),
        _ending("meeting", "9 December 2024", "The board will meet on 9 December 2024"),
        _ending("subsidiary", "opens", "A subsidiary plans to hire until March 2025"),
    ],
)
def test_far_past_or_ordinary_date_is_not_an_item(item):
    assert _items(item) == []


def test_soonest_endings_come_first_and_leave_room():
    ends = [
        _ending("lease_end_date", f"31 March {year}", f"The {name} lease ends on 31 March {year}")
        for name, year in (("Agra", 2027), ("Bhopal", 2025), ("Cuttack", 2026), ("Daman", 2026))
    ]
    late = _ending("lease_end_date", "31 May 2027", "The Erode lease ends on 31 May 2027")
    found = [i.fact.value for i in _items(late, *ends)]
    assert found == ["31 March 2025", "31 March 2026", "31 March 2026", "31 March 2027"]


def test_what_the_business_depends_on_comes_before_a_limit_on_selling_shares():
    fund = _ending(
        "sale_date", "1 December 2024", "The fund may not sell shares until 1 December 2024"
    )
    assert [i.fact.metric for i in _items(fund, LEASE)] == ["lease_end_date", "sale_date"]


def test_ending_in_the_brief_is_recognised_by_its_date():
    items = _items(LEASE)
    ok = "## 3. Bear case\n- The lease of the largest plant runs out in June 2026 [S1]."
    vague = "## 3. Bear case\n- The lease of the largest plant will end [S1]."
    assert check_material_items(ok, items) == []
    assert len(check_material_items(vague, items)) == 1


# --- another owner's share of the profit ---


def _share(amount, period="Q2 FY25"):
    return fact(
        "S1",
        "non_controlling_share_of_profit",
        amount,
        period=period,
        statement=f"₹{amount} crore of the profit belongs to the non-controlling shareholder",
    )


def _profit(amount, period="Q2 FY25"):
    return fact("S1", "profit_after_tax", amount, period=period, statement="Profit after tax")


def test_large_outside_share_of_profit_is_an_item():
    (found,) = _items(_profit("80"), _share("20"))
    assert (found.category, found.fact.value) == (MaterialCategory.OUTSIDE_SHARE, "20")


def test_small_outside_share_is_not_an_item():
    assert _items(_profit("80"), _share("1")) == []


def test_only_the_latest_outside_share_is_an_item():
    found = _items(_profit("80"), _share("13", "Q2 FY24"), _share("20"))
    assert [i.fact.value for i in found] == ["20"]


# --- one deal, one entry ---


def _deal(value, statement, unit="₹ crore", **more):
    return fact("S1", "project", value, unit, statement=statement, flag="acquisition", **more)


def test_one_deal_does_not_fill_the_list():
    found = _items(
        _deal("900", "Won the Narmada bridge project worth ₹900 crore"),
        _deal("signed", "The Narmada agreement was signed on 3 July 2024", ""),
        _deal("January 2025", "Work on Narmada is to begin in January 2025", ""),
        _deal("fifth", "Narmada takes the company to a fifth state", ""),
    )
    assert [i.fact.value for i in found] == ["900"]


def test_new_amount_or_another_deal_is_kept():
    found = _items(
        _deal("900", "Bought Narmada Foods for ₹900 crore"),
        _deal("60", "A further ₹60 crore is payable for Narmada Foods"),
        _deal("bought", "Bought Kaveri Oils for an undisclosed sum", ""),
    )
    assert len(found) == 3
