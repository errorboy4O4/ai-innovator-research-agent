"""A share split changes the face value; it does not correct an earlier figure.

Bug: the old face value was marked as superseded, so briefs listed it as an open question
and said that the new value could not be found. Synthetic data.
"""

import pytest
from factories import clean_document, fact, triage

from research_agent import extract
from research_agent.extract import extract_facts
from research_agent.models import FactStatus
from research_agent.reconcile import reconcile

SPLIT = (
    "Each equity share of face value ₹10 was sub-divided into two equity shares of face "
    "value ₹5, with record date 9 August 2024."
)


def _status(monkeypatch, body, quote, metric="face_value", value="10", unit="₹"):
    item = {
        "metric": metric, "value": value, "unit": unit, "period": "before 9 August 2024",
        "fact_type": "reported_figure", "statement": f"{metric} was {value}", "quote": quote,
        "status": "superseded",
    }  # fmt: skip
    monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: [item])
    (kept,), _ = extract_facts(clean_document(body), triage("S1"))
    return kept.status


@pytest.mark.parametrize(
    "quote",
    [
        SPLIT,
        "The stock split changed the face value from ₹10 to ₹5.",
        "After the bonus issue, shares rose from 10 crore to 20 crore.",
        "The consolidation of shares raised the face value from ₹10 to ₹100.",
    ],
)
def test_terms_before_a_split_are_not_a_corrected_figure(monkeypatch, quote):
    # The document also corrects something else, so it does contain a correction.
    body = f"{quote} Revenue for Q1 FY25 was restated from ₹300 crore to ₹290 crore."
    assert _status(monkeypatch, body, quote) == FactStatus.CURRENT


@pytest.mark.parametrize(
    "remark",
    [
        "Figures for earlier periods have not been restated.",
        "Prior-period figures are not restated.",
        "There was no restatement of earlier figures.",
        "The company did not revise its earlier figures.",
    ],
)
def test_a_statement_that_nothing_was_restated_is_not_a_correction(monkeypatch, remark):
    quote = "Capacity was 90 crore metres until March."
    assert _status(monkeypatch, f"{quote} {remark}", quote, "capacity", "90", "crore metres") == (
        FactStatus.CURRENT
    )


def test_a_real_correction_is_still_superseded(monkeypatch):
    quote = "Revenue for Q1 FY25 was restated from ₹300 crore to ₹290 crore."
    body = f"{SPLIT} Other figures have not been restated. {quote}"
    status = _status(monkeypatch, body, quote, "revenue", "300", "₹ crore")
    assert status == FactStatus.SUPERSEDED


def test_corrected_figure_is_linked_when_the_two_have_different_names():
    facts = [
        fact("S1", "cotton_stock_old", "80", fact_id="OLD", status=FactStatus.SUPERSEDED),
        fact("S1", "cotton_stock_new", "72", fact_id="NEW"),
        fact("S1", "wool_stock", "5", fact_id="OTHER"),
    ]
    verified, conflicts, _ = reconcile(facts, [triage("S1")])
    by_id = {v.fact.fact_id: v for v in verified}
    assert by_id["OLD"].superseded_by == "NEW"
    assert by_id["NEW"].preferred and by_id["OTHER"].preferred
    assert conflicts == []


def test_corrected_figure_that_is_missing_is_still_reported_as_missing():
    facts = [
        fact("S1", "cotton_stock_old", "80", fact_id="OLD", status=FactStatus.SUPERSEDED),
        fact("S1", "cotton_stock_new", "72", period="Q2 FY24", fact_id="LAST_YEAR"),
        fact("S2", "cotton_stock_new", "71", fact_id="ANOTHER_SOURCE"),
    ]
    verified, _, _ = reconcile(facts, [triage("S1"), triage("S2", "news")])
    assert {v.fact.fact_id: v.superseded_by for v in verified}["OLD"] is None
