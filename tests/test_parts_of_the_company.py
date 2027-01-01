"""Figures for one state, region or product line are parts of the total, not rivals to it."""

import pytest
from factories import clean_document, fact, triage

from research_agent.entities import assign_entities
from research_agent.reconcile import reconcile
from research_agent.write import _format_conflicts

COMPANY = "Zenora Paints Ltd"
DOCS = [clean_document("Zenora Paints Ltd announced its results.")]
ROWS = [("Karnataka", "520"), ("Kerala", "310"), ("Punjab", "170")]


def _assigned(facts):
    assign_entities(facts, DOCS, COMPANY)
    return facts


def _parts(source="S2", metric="revenue", rows=ROWS, statement="Revenue in {} was ₹{} crore"):
    return [
        fact(source, metric, value, statement=statement.format(name, value),
             quote=f"{name} | 12 | {value}", fact_id=f"{source}_F{i}")
        for i, (name, value) in enumerate(rows, start=1)
    ]  # fmt: skip


def _total(source="S1", value="1,000", metric="revenue_from_operations"):
    return fact(source, metric, value, statement=f"Revenue was ₹{value} crore", fact_id=source)


def test_state_figures_do_not_conflict_with_the_total():
    facts = _assigned([_total(), *_parts()])
    verified, conflicts, _ = reconcile(facts, [triage("S1"), triage("S2")])
    assert conflicts == []
    assert [f.entity for f in facts] == ["", "Karnataka", "Kerala", "Punjab"]
    assert all(v.preferred for v in verified)


def test_a_single_state_figure_is_recognised_beside_the_total():
    facts = _assigned([_total(), _parts()[0]])
    assert [f.entity for f in facts] == ["", "Karnataka"]


def test_rows_named_only_in_the_table_are_parts_if_they_add_up_to_the_total():
    parts = _parts(statement="Revenue for the quarter was ₹{1} crore")
    facts = _assigned([_total(), *parts])
    assert [f.entity for f in facts] == ["", "Karnataka", "Kerala", "Punjab"]


def test_rows_that_do_not_add_up_stay_in_conflict():
    parts = _parts(statement="Revenue for the quarter was ₹{1} crore")[:2]
    facts = _assigned([_total(), *parts])
    assert [f.entity for f in facts] == ["", "", ""]


def test_product_lines_are_parts_too():
    rows = [("Decorative paints", "600"), ("Industrial coatings", "400")]
    parts = _parts(rows=rows, statement="Revenue from {} was ₹{} crore")
    facts = _assigned([_total(), *parts])
    assert [f.entity for f in facts] == ["", "Decorative paints", "Industrial coatings"]


def test_two_sources_can_still_disagree_about_one_state():
    other = fact("S3", "revenue", "560", statement="Revenue in Karnataka was ₹560 crore")
    facts = _assigned([_total(), *_parts(), other])
    _, conflicts, _ = reconcile(facts, [triage("S1"), triage("S2"), triage("S3", "news")])
    assert [(c.metric, len(c.facts)) for c in conflicts] == [("karnataka_revenue", 2)]


@pytest.mark.parametrize(
    "statement",
    [
        "Revenue in Q2 FY25 was ₹900 crore",
        "Revenue in September 2024 quarter was ₹900 crore",
        "Revenue in FY25 was ₹900 crore",
        "Revenue from Operations was ₹900 crore",
        "Revenue in India's paint market leader Zenora was ₹900 crore",
        "Revenue at Zenora Paints was ₹900 crore",
        "Revenue was ₹900 crore in the quarter, helped by demand in Kerala",
        "Revenue was ₹900 crore according to Business Daily",
    ],
)
def test_a_rival_total_is_not_taken_for_a_part(statement):
    rival = fact("S2", "revenue", "900", statement=statement, quote="Revenue | 900")
    facts = _assigned([_total(), rival])
    assert facts[1].entity == ""
    _, conflicts, _ = reconcile(facts, [triage("S1"), triage("S2", "news")])
    assert len(conflicts) == 1


def test_a_place_is_left_alone_when_nothing_disagrees():
    one = fact("S1", "capacity", "80", "MW", statement="Capacity in Kerala was 80 MW")
    facts = _assigned([one])
    assert facts[0].entity == ""


def test_a_document_that_contradicts_itself_loses_to_one_that_does_not():
    """If the parts cannot be named, the source that gives one figure is the safer one."""
    unclear = [
        fact("S2", "revenue", v, statement=f"Revenue was ₹{v} crore", fact_id=f"S2_F{i}")
        for i, v in enumerate(["640", "260"], start=1)
    ]
    later = triage("S2").model_copy(update={"published": triage("S2").published.replace(day=20)})
    _, conflicts, _ = reconcile([_total(), *unclear], [triage("S1"), later])
    (conflict,) = conflicts
    assert conflict.preferred_fact_id == "S1"
    assert "gives more than one figure" in conflict.resolution


def test_the_writer_sees_what_each_figure_of_one_source_is_about():
    facts = [
        fact("S1", "amount_used", "31", statement="₹31 crore was used for new plants", fact_id="A"),
        fact("S1", "amount_used", "148", statement="₹148 crore was used for debt", fact_id="B"),
    ]
    _, conflicts, _ = reconcile(facts, [triage("S1")])
    shown = _format_conflicts(conflicts)
    assert "₹31 crore was used for new plants" in shown and "used for debt" in shown


@pytest.mark.parametrize(
    "statement, given, expected",
    [
        ("Gain on Old mill land sale was ₹9 crore", "Old mill land sale", ""),
        ("Gain on vans was ₹9 crore", "Gain on vans", ""),
        ("Profit for Q2 FY25 includes ₹9 crore from surplus plots", "surplus plots", ""),
        ("Profit of Kerala includes ₹9 crore from surplus plots", "Kerala", "Kerala"),
        ("Revenue includes ₹9 crore of Export sales", "Export sales", "Export sales"),
    ],
)
def test_a_sale_or_what_was_sold_is_not_an_owner(statement, given, expected):
    gain = fact("S1", "amount", "9", statement=statement, entity=given)
    assign_entities([gain], [clean_document(statement)], "Zenora Paints Ltd")
    assert gain.entity == expected
