"""Regression tests from the December 2026 QA pass on verification and material items."""

import pytest
from factories import fact, triage

from research_agent import verify
from research_agent.llm import LLMError
from research_agent.materiality import MaterialCategory, categorise, select_material_items
from research_agent.models import VerifiedFact
from research_agent.verify import code_verify, llm_critic, verify_and_repair

FILLER = " ".join(["The company serves many buyers in several regions of the country."] * 26)
BRIEF = f"""# Acme Widgets Ltd (ACME): research brief
*As of 1 Dec 2024. For information only; this is not investment advice.*

## 1. Snapshot
Acme makes widgets [S1]. Revenue was ₹1,320 crore in Q2 FY25, up 18.9% [S1].

## 2. Bull case
- The order book was ₹2,400 crore as of 30 September 2024 [S1, S2].
- It grew 26.3% in a year (our calculation) [S1].

## 3. Bear case
- A tax demand of ₹46.3 crore is pending [S1].

## 4. Open questions
- One article gives revenue of ₹1,500 crore [S3]; we used the filing's ₹1,320 crore [S1].
- {FILLER}

## 5. Sources
| ID | Publisher | Date | Type | Used for | Reliability |
|---|---|---|---|---|---|
| S1 | Acme | 2024-11-05 | Filing | Results | High |
| S2 | Acme | 2024-11-06 | Transcript | Orders | High |
| S3 | News Daily | 2024-11-06 | News | Conflict | Medium |
| S4 | Tips Blog | 2024-11-07 | Blog | Not used: promotional | Low |
| S5 | Other Acme | 2024-11-07 | News | Excluded: different company | Low |
| S6 | Old Filing | 2022-01-07 | Filing | Not used: old | Medium |
"""
TRIAGE = [
    triage("S1"),
    triage("S2", "official_transcript"),
    triage("S3", "news"),
    triage("S4", "blog", reliability="low", usable="limited"),
    triage("S5", "news", usable="excluded"),
    triage("S6", stale=True, usable="limited"),
]
IDS = {t.doc_id for t in TRIAGE}
FACTS = [
    VerifiedFact(fact=fact("S1", "revenue", "1,320"), preferred=True),
    VerifiedFact(fact=fact("S1", "revenue_growth_yoy", "+18.9", "%"), preferred=True),
    VerifiedFact(fact=fact("S1", "order_book", "2,400"), preferred=True),
    VerifiedFact(fact=fact("S1", "tax_demand", "46.3"), preferred=True),
    VerifiedFact(fact=fact("S2", "order_book", "2,400"), preferred=True),
    VerifiedFact(fact=fact("S3", "revenue", "1,500"), superseded_by="x"),
    VerifiedFact(fact=fact("S6", "net_debt", "35"), is_historical=True),
]
CALCS = [fact("S1", "order_book_growth_yoy", "26.3%", "%", statement="2,400 / 1,900 - 1 = 26.3%")]


def _issues(brief, items=None):
    return code_verify(brief, TRIAGE, IDS, items, FACTS, CALCS)


def test_good_brief_passes():
    assert _issues(BRIEF) == []


@pytest.mark.parametrize(
    "old, new, expected",
    [
        ("[S1, S2]", "[S1, S99]", "S99"),
        ("[S1, S2]", "[S1, S5]", "S5"),
        ("[S1, S2]", "[S1, S4]", "S4"),
        ("| S2 |", "| X |", "S2"),
        ("₹1,320 crore in Q2", "₹1,390 crore in Q2", "1,390"),
        ("up 18.9%", "up 81.9%", "81.9"),
        ("₹1,320 crore in Q2", "₹1,320 lakh in Q2", "1,320 lakh"),
        ("₹1,320 crore in Q2", "₹1,500 crore in Q2", "1,500"),
        ("₹46.3 crore is pending [S1]", "₹46.3 crore is pending [S2]", "46.3"),
        (" (our calculation)", "", "our calculation"),
        ("up 18.9% [S1]", "up 18.9%", "Untagged"),
        ("- A tax demand of ₹46.3 crore is pending [S1].\n", "", "Bear case"),
        ("## 4. Open questions", "## 4. Open questions\n## 4. Open questions", "Open questions"),
        ("widgets [S1].", "widgets [S1]. It is a multi-bagger [S1].", "multibagger"),
        ("widgets [S1].", "widgets [S1]. The target price is high [S1].", "price target"),
        ("widgets [S1].", "widgets [S1]. Net debt is ₹35 crore [S6].", "S6"),
    ],
)
def test_defects_are_found(old, new, expected):
    assert old in BRIEF
    issues = _issues(BRIEF.replace(old, new))
    assert any(expected in i for i in issues), issues


@pytest.mark.parametrize(
    "old, new",
    [
        ("₹1,320 crore in Q2 FY25, up 18.9% [S1]", "₹1,320 crore, up 18.9 percent [S1]"),
        ("₹46.3 crore", "Rs 4,630 lakh"),
        ("Acme makes widgets [S1].", "Acme makes widgets."),
        ("is pending [S1]", "is pending. [S1]"),
        ("widgets [S1].", "widgets [S1]. Debt was ₹35 crore as of March 2022 [S6]."),
        ("- One article", "- The debt is guaranteed by the parent. One article"),
        ("- One article", "- A blog [S4] gave an unsupported price target. One article"),
    ],
)
def test_acceptable_variations_pass(old, new):
    assert old in BRIEF
    assert _issues(BRIEF.replace(old, new)) == []


# --- material items --------------------------------------------------------------------


def _items(*facts, sources=None):
    return select_material_items(list(facts), sources or TRIAGE)


@pytest.mark.parametrize(
    "value, unit, text",
    [
        ("12,34,567", "₹", "₹12,34,567"),
        ("46.30", "₹ crore", "₹46.3 crore"),
        ("46,32,18,450", "₹", "₹46.32 crore"),
        ("850", "₹ lakh", "₹8.5 crore"),
    ],
)
def test_material_figure_is_recognised_however_it_is_written(value, unit, text):
    items = _items(fact("S1", "tax_demand", value, unit, statement="Tax demand order received"))
    brief = BRIEF.replace("₹46.3 crore", text)
    assert not [i for i in verify.check_material_items(brief, items)]


@pytest.mark.parametrize(
    "value, unit, body",
    [
        ("9", "%", "- Results for 9M FY25 were weak [S9]."),
        ("19", "₹ crore", "- The filing is dated 19 January 2025 [S1]."),
        ("40", "₹ crore", "- Exports were 40% of sales [S1]."),
    ],
)
def test_unrelated_number_does_not_satisfy_a_material_item(value, unit, body):
    items = _items(fact("S1", "deposit", value, unit, flag="related_party"))
    brief = BRIEF.replace("- A tax demand of ₹46.3 crore is pending [S1].", body)
    assert verify.check_material_items(brief, items)


def test_material_item_in_the_bull_case_only_is_missing():
    items = _items(fact("S1", "deposit", "40", flag="related_party"))
    brief = BRIEF.replace("## 3.", "- A ₹40 crore deposit [S1].\n\n## 3.")
    assert verify.check_material_items(brief, items)


def test_different_items_with_the_same_amount_are_both_kept():
    items = _items(
        fact("S1", "tax_demand", "40", statement="Income tax demand of ₹40 crore for FY22"),
        fact(
            "S1", "arbitration_claim", "40", statement="A supplier's arbitration claim, ₹40 crore"
        ),
    )
    assert len(items) == 2


def test_the_same_item_from_two_sources_is_kept_once():
    items = _items(
        fact("S3", "tax_demand", "40", statement="The company got a tax demand of ₹40 crore"),
        fact("S1", "tax_demand_order", "4,000", "₹ lakh", statement="Tax demand order received"),
    )
    assert [i.fact.source_id for i in items] == ["S1"]


def test_one_category_cannot_crowd_out_the_others():
    facts = [
        fact(
            "S1", f"auditor_note_{n}", "", "", statement=f"Auditor raised {w}", flag="auditor_event"
        )
        for n, w in enumerate("leases stock tax cash loans grants wages rent fuel".split())
    ]
    facts.append(fact("S1", "tax_demand", "800", statement="Tax demand of ₹800 crore"))
    facts.append(fact("S1", "penalty", "900", statement="Penalty of ₹900 crore imposed"))
    categories = {i.category for i in _items(*facts)}
    assert {MaterialCategory.CONTINGENT_LIABILITY, MaterialCategory.REGULATORY_ACTION} <= categories


def test_low_reliability_source_cannot_force_items_in():
    sources = [triage("S1", "news", reliability="low", usable="limited")]
    assert _items(fact("S1", "x", "1", flag="auditor_event"), sources=sources) == []


@pytest.mark.parametrize(
    "statement",
    [
        "Auditor remuneration was ₹0.6 crore",
        "The auditor was re-appointed for five years",
        "There were no exceptional items in the quarter",
        "As per the regulatory filing, revenue rose",
        "Peak power demand of 30 GW helped volumes",
        "The managing director said payment terms improved",
        "The auditor issued an unmodified opinion",
    ],
)
def test_ordinary_statements_are_not_material_items(statement):
    assert categorise(fact("S1", "note", "1", statement=statement, flag="none")) is None


@pytest.mark.parametrize(
    "statement, flag, category",
    [
        ("Profit includes a gain from the sale of land", "none", "one_off_item"),
        ("GST authorities raised a demand for ₹22 crore", "none", "contingent_liability"),
        ("SEBI issued a warning letter to the company", "none", "regulatory_action"),
        ("The company was fined ₹2 crore", "none", "regulatory_action"),
        ("An impairment of ₹12 crore was booked", "none", "one_off_item"),
        ("Loan to key managerial personnel of ₹3 crore", "none", "related_party"),
        ("Advance given to a sister firm", "Related Party", "related_party"),
    ],
)
def test_material_statements_are_recognised(statement, flag, category):
    assert categorise(fact("S1", "note", "1", statement=statement, flag=flag)).value == category


# --- critic and repair -----------------------------------------------------------------


def _critic(monkeypatch, *replies):
    replies = list(replies)

    def fake(*_args, **_kwargs):
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(verify, "call_llm_json", fake)


@pytest.mark.parametrize(
    "reply, count",
    [
        ({"passed": True, "defects": []}, 0),
        ({"passed": False, "defects": ["Guidance is stated as fact", "Hype"]}, 2),
        ({"passed": True, "defects": ["Pass-through of costs is stated as fact"]}, 1),
        ({"passed": False, "defects": []}, 1),
    ],
)
def test_critic_reply(monkeypatch, reply, count):
    _critic(monkeypatch, reply)
    assert len(llm_critic(BRIEF, "facts")) == count


@pytest.mark.parametrize("reply", [{}, [], "PASS", {"defects": "none"}, LLMError("429")])
def test_unusable_critic_reply_is_not_a_pass(monkeypatch, reply):
    _critic(monkeypatch, reply)
    brief, issues, repairs = verify_and_repair(BRIEF, TRIAGE, IDS, lambda b, i: b)
    assert any("critic" in i.lower() for i in issues)
    assert repairs == 0


def test_critic_sees_the_facts(monkeypatch):
    seen = []
    monkeypatch.setattr(
        verify, "call_llm_json", lambda s, p, **k: seen.append(p) or {"passed": True, "defects": []}
    )
    verify_and_repair(BRIEF, TRIAGE, IDS, lambda b, i: b, evidence="FACT TABLE HERE")
    assert "FACT TABLE HERE" in seen[0]


def test_unresolved_critic_defects_are_reported(monkeypatch):
    _critic(monkeypatch, {"passed": False, "defects": ["Recommends buying the stock"]})
    _, issues, repairs = verify_and_repair(BRIEF, TRIAGE, IDS, lambda b, i: b)
    assert repairs == 2
    assert any("Recommends buying" in i for i in issues)


def test_best_draft_is_returned_not_the_last(monkeypatch):
    _critic(monkeypatch, {"passed": False, "defects": ["Minor wording"]})
    brief, _, _ = verify_and_repair(BRIEF, TRIAGE, IDS, lambda b, i: "garbage")
    assert brief == BRIEF


def test_failed_repair_keeps_the_draft(monkeypatch):
    _critic(monkeypatch, {"passed": False, "defects": ["Minor wording"]})

    def repair(_brief, _issues):
        raise LLMError("quota")

    brief, issues, repairs = verify_and_repair(BRIEF, TRIAGE, IDS, repair)
    assert brief == BRIEF
    assert issues and repairs == 0
