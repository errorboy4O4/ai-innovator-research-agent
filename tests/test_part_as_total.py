"""The brief must not give one state's or subsidiary's figure as the whole company's.

Bug: a brief gave one state's revenue as the company's, and passed, because the figure is
in the facts and the source is right. Synthetic data.
"""

import pytest
from factories import fact, triage

from research_agent.models import VerifiedFact
from research_agent.verify import check_part_figures, code_verify

TRIAGE = [triage("S1"), triage("S2")]


def _fact(source, metric, value, entity="", preferred=True, **kwargs):
    f = fact(source, metric, value, **kwargs)
    f.entity = entity
    return VerifiedFact(fact=f, preferred=preferred)


FACTS = [
    _fact("S1", "revenue_from_operations", "1,000"),
    _fact("S2", "total_revenue", "1,000"),
    _fact("S2", "revenue", "520", "Karnataka"),
    _fact("S2", "revenue", "310", "Kerala state segment"),
    _fact("S2", "ebitda", "(14)", "Kerala state segment"),
    _fact("S2", "revenue", "90", "Orvane Fabrics"),
]


def _brief(line, section=2):
    parts = ["## 1. Snapshot", "## 2. Bull case", "## 3. Bear case", "## 4. Open questions"]
    parts[section - 1] += f"\n{line}"
    return "\n\n".join([*parts, "## 5. Sources"])


def _issues(line, section=2, facts=FACTS):
    return check_part_figures(_brief(line, section), facts, TRIAGE)


@pytest.mark.parametrize("section", [1, 2, 3, 4])
def test_part_given_as_the_total_is_reported(section):
    issues = _issues("- Revenue was ₹520 crore in Q2 FY25 [S2].", section)
    assert len(issues) == 1
    assert "₹520 crore" in issues[0] and "Karnataka" in issues[0]


def test_false_conflict_between_part_and_total_is_reported():
    line = "- Revenue differs between S1 (₹1,000 crore) and S2 (₹520 crore) [S1, S2]."
    assert len(_issues(line, 4)) == 1


@pytest.mark.parametrize(
    "line",
    [
        "- Revenue in Karnataka was ₹520 crore [S2].",
        "- KARNATAKA's revenue was ₹520 crore [S2].",
        "- Kerala brought in revenue of ₹310 crore [S2].",  # without "state segment"
        "- Orvane added revenue of ₹90 crore [S2].",
        # The name is in the sentence before.
        "- Karnataka is the largest state. Revenue there was ₹520 crore [S2].",
        "- Revenue was ₹1,000 crore [S1, S2].",
        "- Revenue was ₹1,000 crore [S2].",
    ],
)
def test_named_parts_and_real_totals_are_accepted(line):
    assert _issues(line) == []


def test_name_in_another_bullet_is_not_enough():
    assert len(_issues("- Karnataka is growing [S2].\n- Revenue was ₹520 crore [S2].")) == 1


def test_naming_the_wrong_part_is_reported():
    assert len(_issues("- Revenue in Kerala was ₹520 crore [S2].")) == 1


def test_only_figures_that_could_be_taken_for_the_companys_are_checked():
    # No company EBITDA is known, and a broker's target is not one of the company's figures.
    facts = [*FACTS, _fact("S2", "target_price", "680", "Corvo Securities", unit="₹")]
    assert _issues("- EBITDA was a loss of ₹14 crore [S2].", facts=facts) == []
    assert _issues("- One broker has a target of ₹680 [S2].", facts=facts) == []


def test_figure_the_company_also_has_is_accepted():
    # ₹520 crore is the company's own net debt as well.
    facts = [*FACTS, _fact("S2", "net_debt", "520")]
    assert _issues("- Net debt was ₹520 crore [S2].", facts=facts) == []


def test_the_source_cited_decides():
    facts = [*FACTS, _fact("S1", "net_debt", "520")]
    assert _issues("- Net debt was ₹520 crore [S1].", facts=facts) == []
    assert len(_issues("- Revenue was ₹520 crore [S2].", facts=facts)) == 1


def test_any_owner_of_the_figure_may_be_named():
    # One figure, recorded for a segment and for the business bought into that segment.
    facts = [*FACTS, _fact("S2", "acquisition_revenue_contribution", "520", "Velmora Foods")]
    assert _issues("- Newly bought Velmora Foods added ₹520 crore [S2].", facts=facts) == []
    assert _issues("- Revenue in Karnataka was ₹520 crore [S2].", facts=facts) == []
    assert len(_issues("- Revenue was ₹520 crore [S2].", facts=facts)) == 1


def test_different_periods_are_not_confused():
    facts = [
        _fact("S1", "revenue", "1,000", period="Q2 FY25"),
        _fact("S2", "revenue", "520", "Karnataka", period="FY19"),
    ]
    assert _issues("- Revenue was ₹520 crore [S2].", facts=facts) == []


@pytest.mark.parametrize("name", ["total_stores", "stores_total", "stores"])
def test_total_may_be_part_of_the_measures_name(name):
    facts = [
        _fact("S2", name, "143", unit=""),
        _fact("S2", "stores", "61", "Karnataka", unit=""),
    ]
    assert len(_issues("- The company has 61 stores [S2].", facts=facts)) == 1
    assert _issues("- The company has 143 stores [S2].", facts=facts) == []


def test_industry_figures_are_left_to_the_writer():
    facts = [_fact("S1", "revenue_growth_yoy", "26", unit="%"),
             _fact("S2", "revenue_growth_yoy", "34", "the industry", unit="%")]  # fmt: skip
    assert _issues("- Organised retailers grew by 34% [S2].", facts=facts) == []


def test_it_is_part_of_the_verification():
    brief = _brief("- Revenue was ₹520 crore in Q2 FY25 [S2].")
    issues = code_verify(brief, TRIAGE, {"S1", "S2"}, facts=FACTS, own_calcs=[])
    assert any("Karnataka" in i for i in issues)
