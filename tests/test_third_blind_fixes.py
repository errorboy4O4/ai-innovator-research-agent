"""Faults found by the third blind evaluation. Synthetic data.

A price change was reported as a correction, two owners' shares as a conflict, a denial as a
holding, and a due date in the brief as missing. A Sources table came out blank.
"""

import pytest
from factories import clean_document, fact, triage

from research_agent import extract
from research_agent.entities import assign_entities
from research_agent.materiality import MaterialCategory, MaterialItem
from research_agent.models import FactStatus, VerifiedFact
from research_agent.periods import canonical_period
from research_agent.reconcile import reconcile
from research_agent.verify import check_denials, check_material_items
from research_agent.write import _format_fact, rebuild_sources_table


def _extract(monkeypatch, body, *entries):
    monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: {"facts": list(entries)})
    return extract.extract_facts(clean_document(body), triage("S1"))[0]


def _entry(metric, value, unit, period, statement, quote, **more):
    keys = ("metric", "value", "unit", "period", "statement", "quote")
    fields = dict(zip(keys, (metric, value, unit, period, statement, quote)))
    return {**fields, "fact_type": "reported_figure", **more}


def _conflicts(facts):
    return reconcile(facts, [triage(i) for i in dict.fromkeys(f.source_id for f in facts)])[1]


# --- a new price is not a correction ---

TOLL = "The toll per truck went up from ₹310 to ₹355 with effect from 1 October 2024."


@pytest.mark.parametrize("old_period", ["before 1 October 2024", "1 October 2024", "Q3 FY25"])
def test_old_and_new_price_are_not_a_conflict(monkeypatch, old_period):
    facts = _extract(
        monkeypatch,
        TOLL,
        _entry("toll", "355", "₹", "from 1 October 2024", "The toll is ₹355", TOLL),
        _entry("toll", "310", "₹", old_period, "The toll was ₹310", TOLL, status="superseded"),
    )
    assert [f.status for f in facts] == [FactStatus.CURRENT] * 2
    assert _conflicts(facts) == []


@pytest.mark.parametrize(
    "text",
    [
        "Revenue for the quarter was corrected from ₹310 crore to ₹355 crore.",
        "Revenue was restated from ₹310 crore to ₹355 crore with effect from 1 October 2024.",
    ],
)
def test_corrected_figure_still_replaces_the_old_one(monkeypatch, text):
    facts = _extract(
        monkeypatch,
        text,
        _entry("revenue", "355", "₹ crore", "Q2 FY25", "Revenue was ₹355 crore", text),
        _entry("revenue", "310", "₹ crore", "Q2 FY25", "Was ₹310", text, status="superseded"),
    )
    assert facts[1].status == FactStatus.SUPERSEDED
    assert len(_conflicts(facts)) == 1


def test_period_before_a_date_is_not_the_period_from_it():
    before, after = (canonical_period(p) for p in ("before 1 July 2024", "from 1 July 2024"))
    assert before != after
    assert canonical_period("prior to 1 July 2024") == before


# --- two owners' shares ---


def _shares(a, b, quote_b=None):
    quote = f"Zenith Ports is {a}% owned; the state holds the other {b}%."
    facts = [
        fact("S1", "holding", a, "%", quote=quote, entity="Zenith Ports"),
        fact("S1", "holding", b, "%", quote=quote_b or quote, entity="Zenith Ports"),
    ]
    return _conflicts(facts)


def test_two_shares_of_one_whole_are_not_a_conflict():
    assert _shares("64", "36") == []


def test_shares_that_do_not_add_up_are_still_a_conflict():
    assert len(_shares("64", "46")) == 1
    assert len(_shares("64", "36", quote_b="The holding was 36%.")) == 1


# --- a denial is not a holding ---

DENIAL = fact(
    "S1",
    "broker_holding",
    "2",
    "%",
    statement="The broker does not hold 2% or more of the shares",
    quote="We do not hold 2% or more of the company's shares.",
)


def _denials(line, *facts):
    brief = f"## 4. Open questions\n- {line} [S1]."
    return check_denials(brief, [VerifiedFact(fact=f, preferred=True) for f in facts or [DENIAL]])


def test_denied_holding_given_as_a_holding_is_reported():
    assert len(_denials("The broker holds a 2% stake")) == 1


@pytest.mark.parametrize(
    "line",
    [
        "The broker says it does not hold 2% or more",
        "The broker denies holding 2% or more",
        "The broker holds less than 2%",
    ],
)
def test_denial_given_as_a_denial_is_accepted(line):
    assert _denials(line) == []


def test_figure_that_another_fact_states_is_accepted():
    assert _denials("Margins rose 2%", DENIAL, fact("S1", "margin_growth", "2", "%")) == []


def test_loss_or_absence_with_a_figure_is_not_a_denial():
    f = fact("S1", "debt", "40", statement="Debt was ₹40 crore, not including leases")
    assert _denials("Debt was ₹40 crore", f) == []


def test_writer_sees_the_sentence_of_a_denial():
    assert "does not hold 2%" in _format_fact(VerifiedFact(fact=DENIAL, preferred=True))


# --- a due date in the brief ---

DUE = MaterialItem(
    fact=fact(
        "S1",
        "repayment_date",
        "9 March 2025",
        "",
        statement="The Series K notes fall due in one payment on 9 March 2025",
    ),
    category=MaterialCategory.DEBT_COVENANT,
)


@pytest.mark.parametrize(
    "line",
    [
        "The Series K notes of ₹90 crore fall due on 9 March 2025, but no new loan is agreed",
        "Notes must be repaid in March 2025, and the company has not arranged the money",
    ],
)
def test_due_date_beside_a_denial_is_found(line):
    assert check_material_items(f"## 3. Bear case\n- {line} [S1].", [DUE]) == []


@pytest.mark.parametrize(
    "line",
    ["The Series K notes are large [S1].", "A plant opens in March 2025 [S2].", "March 2025 [S2]."],
)
def test_missing_due_date_is_still_reported(line):
    assert len(check_material_items(f"## 3. Bear case\n- {line}", [DUE])) == 1


# --- the Sources table ---


def _sources(table, body="Revenue rose [S1]."):
    docs = [clean_document("x", doc_id=i) for i in ("S1", "S2")]
    brief = f"## 2. Bull case\n- {body}\n\n## 5. Sources\n{table}"
    return rebuild_sources_table(brief, docs, [triage("S1"), triage("S2")]).splitlines()[-2:]


@pytest.mark.parametrize(
    "table",
    [
        "| ID | Publisher | Used for |\n|---|---|---|\n| S1 | X | Results |",
        "| Publisher | ID | Date | Used for |\n|---|---|---|---|\n| X | [S1] | 2024 | Results |",
        "| ID | Publisher | Date | Type | Used for | Reliability |\n|---|---|---|---|---|---|\n"
        "| S1 | X | 2024 | filing | Results | high |",
    ],
)
def test_note_is_kept_whatever_the_columns(table):
    first, second = _sources(table)
    assert "| Results |" in first
    assert "| Not cited |" in second


@pytest.mark.parametrize(
    "table", ["", "- S1: results", "| ID | Publisher |\n|---|---|\n| S1 | X |"]
)
def test_cited_source_without_a_note_is_not_called_uncited(table):
    first, second = _sources(table)
    assert "| Bull case |" in first
    assert "| Not cited |" in second


# --- facts about terms come in a list of their own ---


def test_terms_are_read_as_facts(monkeypatch):
    body = "Revenue was ₹310 crore. The warranty does not cover tyres."
    revenue = _entry("revenue", "310", "₹ crore", "FY24", "Revenue was ₹310 crore", body[:23])
    term = _entry("warranty", "excludes tyres", "", "", "No cover for tyres", body[24:])
    monkeypatch.setattr(
        extract, "call_llm_json", lambda *a, **k: {"terms": [term], "facts": [revenue]}
    )
    kept, dropped = extract.extract_facts(clean_document(body), triage("S1"))
    assert [f.metric for f in kept] == ["revenue", "warranty"]
    assert [f.fact_id for f in kept] == ["S1_F1", "S1_F2"]
    assert dropped == 0


def test_term_given_in_both_lists_is_kept_once(monkeypatch):
    term = _entry("warranty", "excludes tyres", "", "", "No cover", "The warranty excludes tyres.")
    monkeypatch.setattr(
        extract, "call_llm_json", lambda *a, **k: {"terms": [term], "facts": [dict(term)]}
    )
    kept, dropped = extract.extract_facts(clean_document(term["quote"]), triage("S1"))
    assert (len(kept), dropped) == (1, 0)


# --- sales to one customer are not the company's revenue ---


def _customer_facts(statement, quote="Sales were ₹147 crore."):
    facts = [
        fact("S1", "revenue", "612", period="FY24", statement="Revenue was ₹612 crore in FY24"),
        fact("S2", "sales", "147", period="FY24", statement=statement, quote=quote),
    ]
    assign_entities(facts, [clean_document("x", doc_id=i) for i in ("S1", "S2")], "Zenith Ltd")
    return facts


@pytest.mark.parametrize(
    "statement, quote",
    [
        ("Sales to this customer were ₹147 crore in FY24", "x"),
        ("Revenue from the largest customer was ₹147 crore in FY24", "x"),
        ("Sales were ₹147 crore in FY24", "Sales to one client were ₹147 crore in FY24."),
    ],
)
def test_sales_to_one_customer_are_not_rival_revenue(statement, quote):
    facts = _customer_facts(statement, quote)
    assert [f.entity for f in facts] == ["", "one customer"]
    assert _conflicts(facts) == []


@pytest.mark.parametrize(
    "statement",
    [
        "Sales to customers were ₹147 crore in FY24",
        "Sales were ₹147 crore in FY24, helped by sales to one customer",
        "Revenue was ₹147 crore after a large customer left",
    ],
)
def test_company_revenue_that_mentions_customers_is_still_compared(statement):
    facts = _customer_facts(statement)
    assert facts[1].entity == ""
    assert len(_conflicts(facts)) == 1
