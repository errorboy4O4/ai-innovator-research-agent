"""Figures about a subsidiary or another company are kept apart from the company's own.

Bug: a subsidiary's margin and revenue were grouped with the whole group's and reported
as conflicts, and the writer was not told whose figure it was. Synthetic data.
"""

import pytest
from factories import clean_document, fact, triage

from research_agent import extract
from research_agent.entities import assign_entities
from research_agent.extract import extract_all
from research_agent.models import VerifiedFact
from research_agent.reconcile import reconcile
from research_agent.write import build_writer_payload

COMPANY = "Zenith Textiles Ltd"
FILING = clean_document(
    "Zenith Textiles Ltd (NSE: ZENITH) announced results. They include Orvane Fabrics Pvt Ltd, "
    "acquired for ₹90 crore. Orvane contributed revenue of ₹60 crore in Q2 FY25. "
    "Zenith Holdings LLP is a promoter entity.",
    source="Zenith Textiles Ltd, investor relations",
)


def _entity(metric, statement, entity="", quote=""):
    f = fact("S1", metric, "60", statement=statement, quote=quote or statement)
    f.entity = entity
    assign_entities([f], [FILING], COMPANY)
    return f.entity


@pytest.mark.parametrize(
    "metric, statement",
    [
        ("revenue", "Orvane contributed revenue of ₹60 crore in Q2 FY25"),
        ("revenue", "Revenue of Orvane Fabrics Pvt Ltd was ₹60 crore"),
        ("ebitda", "Orvane's EBITDA was ₹60 crore"),
        ("revenue", "Revenue at Orvane was ₹60 crore"),
        ("orvane_revenue", "Revenue was ₹60 crore"),
        ("acquisition_cost", "Paid ₹60 crore for Orvane"),
    ],
)
def test_subject_is_read_from_the_statement(metric, statement):
    assert _entity(metric, statement) == "Orvane Fabrics"


@pytest.mark.parametrize(
    "metric, statement",
    [
        ("revenue", "Revenue was ₹60 crore"),
        ("revenue", "Zenith Textiles' revenue was ₹60 crore"),
        ("revenue", "Revenue of Zenith was ₹60 crore"),
        # The whole group's figure, with the purchase given as a reason for it.
        ("revenue", "Revenue rose to ₹60 crore after the acquisition of Orvane"),
        ("revenue", "Orvane's acquisition lifted revenue to ₹60 crore"),
        ("revenue", "Revenue was ₹60 crore, helped by the growth of Orvane"),
        ("revenue", "Revenue including Orvane was ₹60 crore"),
    ],
)
def test_the_companys_own_figure_has_no_entity(metric, statement):
    assert _entity(metric, statement) == ""


@pytest.mark.parametrize(
    "given, expected",
    [
        ("Orvane", "Orvane Fabrics"),
        ("Orvane Fabrics Private Limited", "Orvane Fabrics"),
        ("Zenith Holdings LLP", "Zenith Holdings"),
        # Names for the company itself.
        ("Zenith Textiles Limited", ""),
        ("Zenith", ""),
        ("Zenith Textile", ""),
        ("the Company", ""),
        ("Group (consolidated)", ""),
        ("none", ""),
    ],
)
def test_the_models_answer_is_normalised(given, expected):
    statement = "Debt was ₹60 crore. Orvane Fabrics and Zenith Holdings are related"
    assert _entity("debt", statement, entity=given) == expected


def test_an_entity_the_fact_does_not_name_is_ignored():
    # Otherwise a wrong answer could hide a real conflict about the company itself.
    assert _entity("revenue", "Revenue was ₹60 crore", entity="Orvane") == ""


def test_short_form_shared_by_two_companies_stays_short():
    docs = [clean_document("Corvo Steel Ltd and Corvo Power Ltd are customers.")]
    f = fact("S1", "revenue", "60", statement="Corvo's revenue was ₹60 crore")
    f.entity = "Corvo"
    assign_entities([f], docs, COMPANY)
    assert f.entity == "Corvo"


# --- reconciliation --------------------------------------------------------------------


def _with_entity(f, entity):
    f.entity = entity
    return f


def test_subsidiary_figure_does_not_conflict_with_the_group():
    facts = [
        fact("S1", "revenue", "400", fact_id="A"),
        fact("S1", "ebitda", "48", fact_id="B"),
        fact("S1", "ebitda_margin", "12", "%", fact_id="C"),
        _with_entity(fact("S1", "revenue", "60", fact_id="D"), "Orvane Fabrics"),
        _with_entity(fact("S2", "ebitda_margin", "9", "%", fact_id="E"), "Orvane Fabrics"),
    ]
    verified, conflicts, calcs = reconcile(facts, [triage("S1"), triage("S2")])
    assert conflicts == []
    assert all(v.preferred for v in verified)
    # Nor is the group's profit divided by the subsidiary's revenue.
    assert [c.value for c in calcs] == ["12.0%"]


def test_two_sources_can_still_disagree_about_the_subsidiary():
    facts = [
        _with_entity(fact("S1", "revenue", "60"), "Orvane Fabrics"),
        _with_entity(fact("S2", "orvane_revenue", "75"), "Orvane Fabrics"),
    ]
    _, conflicts, _ = reconcile(facts, [triage("S1"), triage("S2", "news")])
    assert len(conflicts) == 1


def test_real_conflict_about_the_group_is_still_found():
    facts = [fact("S1", "revenue", "400"), fact("S2", "revenue", "460")]
    _, conflicts, _ = reconcile(facts, [triage("S1"), triage("S2", "news")])
    assert len(conflicts) == 1


# --- extraction and writing ------------------------------------------------------------


def test_extraction_records_whose_figure_it_is(monkeypatch):
    reply = [
        {
            "metric": "revenue",
            "value": "60",
            "unit": "₹ crore",
            "period": "Q2 FY25",
            "fact_type": "reported_figure",
            "statement": "Orvane contributed revenue of ₹60 crore",
            "quote": "Orvane contributed revenue of ₹60 crore in Q2 FY25",
            "entity": "Orvane Fabrics Pvt Ltd",
        }
    ]
    monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: reply)
    facts, _ = extract_all([FILING], [triage("S1")], "ZENITH")
    assert [f.entity for f in facts] == ["Orvane Fabrics"]


def test_writer_is_told_whose_figure_it_is():
    f = _with_entity(fact("S1", "revenue", "60"), "Orvane Fabrics")
    payload = build_writer_payload(
        "ZENITH", "1 Dec 2024", [triage("S1")], [VerifiedFact(fact=f, preferred=True)], [], [], []
    )
    assert "revenue of Orvane Fabrics: ₹60 crore" in payload
