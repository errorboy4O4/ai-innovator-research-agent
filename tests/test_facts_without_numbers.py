"""Facts that are not numbers reach the writer with their meaning.

Bug: notes such as "from Q1 the figure excludes freight" or "no order has been passed" were
rarely extracted, and the writer was shown only their short value. Synthetic data.
"""

import pytest
from factories import clean_document, fact, triage

from research_agent import extract
from research_agent.config import PROMPTS_DIR
from research_agent.extract import extract_facts
from research_agent.materiality import select_material_items
from research_agent.models import VerifiedFact
from research_agent.write import build_writer_payload

NOTE = "From Q1 FY25, yarn output excludes job work. Earlier figures are unchanged."


def _payload(f):
    return build_writer_payload(
        "ZENITH", "1 Dec 2024", [triage("S1")], [VerifiedFact(fact=f, preferred=True)], [], [], []
    )


def test_writer_sees_what_a_fact_without_a_figure_says():
    f = fact("S1", "yarn_output_basis", "changed", "", statement="Yarn output excludes job work")
    assert "yarn_output_basis: changed (Q2 FY25) -- Yarn output excludes job work" in _payload(f)


def test_facts_with_a_figure_stay_short():
    f = fact("S1", "revenue", "400", statement="Revenue was ₹400 crore after a good season")
    assert "good season" not in _payload(f)


def test_a_fact_without_a_figure_is_kept(monkeypatch):
    item = {
        "metric": "yarn_output_basis", "value": "excludes job work", "period": "from Q1 FY25",
        "fact_type": "reported_figure", "statement": "Yarn output now excludes job work",
        "quote": "From Q1 FY25, yarn output excludes job work.",
    }  # fmt: skip
    monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: [item])
    kept, dropped = extract_facts(clean_document(NOTE), triage("S1"))
    assert len(kept) == 1 and dropped == 0


@pytest.mark.parametrize("topic", ["measured", "not been decided", "leaving", "interest"])
def test_the_prompt_asks_for_them(topic):
    prompt = (PROMPTS_DIR / "extract.md").read_text(encoding="utf-8")
    section = prompt.split("## Facts that are not numbers")[1].split("\n## ")[0]
    assert topic in " ".join(section.split())


def _flagged(statement, source_class):
    f = fact("S1", "holding", "2", "%", statement=statement, flag="related_party")
    return select_material_items([f], [triage("S1", source_class)])


def test_a_brokers_own_stake_is_not_a_related_party_item():
    stake = "Tarang Securities holds 2% of the company"
    assert _flagged(stake, "third_party") == []


def test_a_related_party_deal_reported_by_a_rating_agency_still_is():
    assert _flagged("It gave a loan of 2% of its net worth to a promoter", "third_party")
    # The company's own filing is taken at its word.
    assert _flagged("Kestrel Realty holds 2% of the plant", "official_filing")
