"""A brief that mentions an order, penalty or case must say so if it has since ended.

Bug: a brief said that a plant "faced a closure order" and not that the order had been
revoked, although the facts said so. Synthetic data.
"""

import pytest
from factories import fact

from research_agent.matters import check_ended_matters, has_ended
from research_agent.models import FactType, VerifiedFact

REVOKED = (
    "The closure order issued by the Kerala Pollution Control Board on the Aluva plant in "
    "May 2023 was revoked in July 2023"
)
ORDERED = "The Kerala Pollution Control Board ordered the closure of the Aluva plant"


def _issues(line, *statements, heading="3. Bear case", **changes):
    facts = [
        VerifiedFact(
            fact=fact(f"S{i}", "order", "x", unit="", statement=s, **changes), preferred=True
        )
        for i, s in enumerate(statements, start=1)
    ]
    return check_ended_matters(f"## {heading}\n{line}\n", facts)


@pytest.mark.parametrize(
    "line",
    [
        "- The Aluva plant faced a pollution control board closure order [S2].",
        "- A plant received a regulatory closure order in May 2023 [S2].",
        "- The Kerala board ordered Aluva to be closed, and a new line is delayed [S2].",
        "- The closure order on the Aluva plant has not been lifted [S2].",
    ],
)
def test_ended_order_given_as_if_it_stands_is_reported(line):
    issues = _issues(line, REVOKED, ORDERED)
    assert len(issues) == 1 and "revoked in July 2023" in issues[0]


@pytest.mark.parametrize(
    "line",
    [
        "- The closure order on the Aluva plant was revoked in July 2023 [S1].",
        "- Aluva faced a closure order in May 2023, lifted two months later [S1].",
        "- After a closure order in May 2023 the Aluva plant has run normally since July [S1].",
        "- The Aluva plant has a capacity of 40 tonnes [S1].",
        "- The Kochi office faced a closure order from the fire department [S2].",
    ],
)
def test_order_said_to_have_ended_or_another_subject_is_accepted(line):
    assert _issues(line, REVOKED, ORDERED) == []


def test_snapshot_is_checked_and_the_sources_table_is_not():
    line = "The Aluva plant faced a closure order."
    assert _issues(line, REVOKED, heading="1. Snapshot")
    assert not _issues(line, REVOKED, heading="5. Sources")


@pytest.mark.parametrize(
    "statement, line",
    [
        (
            "The Securities Appellate Tribunal set aside the SEBI penalty of ₹4 crore",
            "- SEBI imposed a penalty of ₹4 crore on the company [S1].",
        ),
        (
            "The GST demand of ₹31 crore was dropped by the Commissioner in Nagpur",
            "- The company faces a GST demand of ₹31 crore [S1].",
        ),
        (
            "The Bombay High Court has stayed the tax demand of ₹12 crore",
            "- A tax demand of ₹12 crore is a contingent liability [S1].",
        ),
        (
            "The CCI closed its investigation into Zenith without a finding",
            "- The CCI is investigating Zenith [S1].",
        ),
        (
            "The export ban on Sona rice was lifted in March 2024",
            "- An export ban applies to Sona rice [S1].",
        ),
    ],
)
def test_other_kinds_of_matter(statement, line):
    assert len(_issues(line, statement)) == 1


@pytest.mark.parametrize(
    "statement",
    [
        "The closure order on the Aluva plant has not been revoked",
        "The closure order on the Aluva plant will be lifted once the filters are fitted",
        "The company has asked for the closure order on the Aluva plant to be quashed",
        "The company expects the closure order on the Aluva plant to be withdrawn",
        "The tribunal dismissed the appeal against the closure order on the Aluva plant",
        "The company withdrew its petition against the closure order on the Aluva plant",
        "The stay on the closure order for the Aluva plant was lifted",
        "The closure order on the Aluva plant was issued in May 2023",
        "The agency withdrew its rating on the Aluva debentures",
        "Demand for cement dropped in Kerala after the Aluva plant opened",
        "The court upheld the penalty on the Aluva plant and dismissed the company's appeal",
        "The court dismissed the company's second appeal and the Aluva plant stays closed",
        "The closure order on the Aluva plant was revoked in May 2023 and reinstated in June 2023",
        "Closure of the Aluva plant was dropped from the plan",
        "The tax demand on the closed Aluva plant dropped by 20% in FY25",
        "The tax demand on the closed Aluva plant dropped by about ₹3 crore",
        "The closure order on the Aluva plant was dismissed by analysts as unimportant",
    ],
)
def test_matter_that_still_stands_has_not_ended(statement):
    assert not has_ended(statement)
    assert _issues("- The Aluva plant faced a closure order [S1].", statement) == []


@pytest.mark.parametrize(
    "statement",
    [
        "On appeal, the GST demand of ₹8 crore was quashed",
        "The tribunal allowed the appeal and set aside the penalty",
        "The order barring the promoter from trading was vacated",
        "Both investigations into the promoter have been closed",
        "In May 2025 the ban was lifted",
        "The GST demand was dropped by a tribunal",
    ],
)
def test_matter_that_has_ended(statement):
    assert has_ended(statement)


@pytest.mark.parametrize(
    "line",
    [
        "- The contract has a penalty clause if Aluva delivers late [S2].",
        "- The NGT imposed a penalty of ₹2 crore on the Aluva plant [S2].",
        "- SEBI imposed a new penalty in June 2025 [S2].",
    ],
)
def test_another_or_a_later_matter_of_the_same_kind_is_accepted(line):
    ended = "The SEBI penalty over the Aluva plant was set aside in July 2023"
    assert _issues(line, ended) == []


def test_promotional_claim_that_a_case_was_dropped_is_not_used():
    claim = "The SEBI case against Zenith has been dropped"
    line = "- SEBI has a case against Zenith [S2]."
    assert _issues(line, claim)
    assert not _issues(line, claim, fact_type=FactType.PROMOTIONAL_CLAIM)
