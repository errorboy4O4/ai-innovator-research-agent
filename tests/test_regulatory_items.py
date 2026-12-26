"""A competition or other regulatory case is recognised, in the facts and in the brief.

Bug: a brief that described a competition investigation in its Bear case was failed for
leaving it out, because the check only knew a few regulators' names. Synthetic data.
"""

import pytest
from factories import fact, triage

from research_agent.materiality import MaterialCategory, categorise, select_material_items
from research_agent.verify import check_material_items


def _item(statement, value="8 October 2024", metric="report_date"):
    f = fact("S1", metric, value, "", statement=statement, flag="regulatory_action")
    return select_material_items([f], [triage("S1")])


def _brief(bear):
    return f"## 3. Bear case\n- {bear} [S1].\n\n## 4. Open questions\n- None.\n\n## 5. Sources\n"


@pytest.mark.parametrize(
    "sentence",
    [
        "The company received an investigation report on 8 October 2024",
        "The Competition Commission of India is looking into its pricing",
        "The CCI has sent the company its report",
        "The antitrust watchdog is examining its pricing",
        "It faces a probe into its pricing",
        "The pollution control board ordered it to stop work",
        "The NGT has asked it to explain the spill",
        "The regulator is looking into the matter",
        "The company was fined",
    ],
)
def test_brief_that_mentions_the_case_passes(sentence):
    items = _item("The company received the investigation report of the authority")
    assert check_material_items(_brief(sentence), items) == []


@pytest.mark.parametrize(
    "sentence",
    [
        "Revenue fell 4%",
        "It faces strong competition from imports",
        "Margins fell as competition grew",
        "The company plans to investigate new markets",
    ],
)
def test_brief_that_leaves_it_out_fails(sentence):
    items = _item("The company received the investigation report of the authority")
    assert len(check_material_items(_brief(sentence), items)) == 1


@pytest.mark.parametrize(
    "statement",
    [
        "The Competition Commission of India began an investigation into yarn pricing",
        "The company is under investigation by the Enforcement Directorate",
        "The CCI has issued an order against the company",
        "An antitrust probe into the company is under way",
        "The pollution control board issued a notice to the Surat mill",
    ],
)
def test_regulatory_facts_are_found_without_the_models_flag(statement):
    f = fact("S1", "case", "open", "", statement=statement)
    assert categorise(f) == MaterialCategory.REGULATORY_ACTION


@pytest.mark.parametrize(
    "statement",
    [
        "Management said competition from imports is rising",
        "The company will investigate options for a new mill",
        "Capacity utilisation was 80%",
        "The company received RBI approval for the remittance",
    ],
)
def test_ordinary_statements_are_not_regulatory(statement):
    assert categorise(fact("S1", "remark", "", "", statement=statement)) is None
