"""Regression tests: material items must reach the writer and the brief.

Bug: the writer received a flat table of ~120 facts and dropped material items (a
related-party loan, a one-off gain); nothing checked that they appeared. All data is
synthetic.
"""

from datetime import date

from research_agent.materiality import MaterialCategory, select_material_items
from research_agent.models import (
    ExtractedFact,
    FactType,
    Reliability,
    SourceClass,
    TriageResult,
    Usability,
    VerifiedFact,
)
from research_agent.verify import check_material_items
from research_agent.write import build_writer_payload


def _f(fact_id, source_id, metric, value, statement, fact_type=FactType.REPORTED_FIGURE, flag=""):
    return ExtractedFact(
        fact_id=fact_id,
        source_id=source_id,
        metric=metric,
        value=value,
        unit="₹ crore",
        period="Q2 FY25",
        fact_type=fact_type,
        statement=statement,
        quote=statement,
        flag=flag,
    )


def _t(doc_id, source_class=SourceClass.OFFICIAL_FILING, usable=Usability.FULL, stale=False):
    return TriageResult(
        doc_id=doc_id,
        entity_match=usable != Usability.EXCLUDED,
        entity_note="",
        source_class=source_class,
        reliability=Reliability.HIGH,
        is_stale=stale,
        usable=usable,
        reason="",
        published=date(2024, 11, 5),
    )


FACTS = [
    _f("A_1", "A", "revenue", "700", "Revenue was ₹700 crore"),
    _f(
        "A_2",
        "A",
        "inter_corporate_deposit",
        "40",
        "The company placed an inter-corporate deposit of ₹40 crore with a promoter group company",
    ),
    _f(
        "A_3",
        "A",
        "exceptional_gain",
        "15",
        "Profit includes an exceptional gain of ₹15 crore on sale of land",
    ),
    _f("B_1", "B", "tax_demand", "22", "Received a tax demand order of ₹22 crore"),
    _f(
        "C_1",
        "C",
        "price_claim",
        "double",
        "Post says the stock could double",
        FactType.PROMOTIONAL_CLAIM,
    ),
    _f("D_1", "D", "penalty", "3", "A penalty of ₹3 crore was imposed on the operator"),
    _f("E_1", "E", "closure_order", "1", "A regulator ordered closure of a plant"),
    _f(
        "A_4", "A", "auditor_change", "resigned", "Statutory auditor resigned", flag="auditor_event"
    ),
]
TRIAGE = [
    _t("A"),
    _t("B"),
    _t("C", SourceClass.BLOG, Usability.LIMITED),
    _t("D", SourceClass.NEWS, Usability.EXCLUDED),
    _t("E", SourceClass.NEWS, Usability.LIMITED, stale=True),
]


def test_material_items_are_selected_by_category():
    items = select_material_items(FACTS, TRIAGE)
    ids = {i.fact.fact_id: i.category for i in items}
    assert ids == {
        "A_2": MaterialCategory.RELATED_PARTY,
        "A_3": MaterialCategory.ONE_OFF_ITEM,
        "B_1": MaterialCategory.CONTINGENT_LIABILITY,
        "A_4": MaterialCategory.AUDITOR_EVENT,
    }


def test_writer_payload_lists_material_items_before_the_fact_table():
    items = select_material_items(FACTS, TRIAGE)
    verified = [VerifiedFact(fact=f, preferred=True) for f in FACTS]
    payload = build_writer_payload("TEST", "1 Dec 2024", TRIAGE, verified, [], [], [], items)
    assert "## Material items" in payload
    material_pos = payload.index("## Material items")
    assert material_pos < payload.index("## Verified fact table")
    assert "inter-corporate deposit of ₹40 crore" in payload[material_pos:]


def test_writer_payload_without_material_items_has_no_section():
    verified = [VerifiedFact(fact=f, preferred=True) for f in FACTS]
    payload = build_writer_payload("TEST", "1 Dec 2024", TRIAGE, verified, [], [], [])
    assert "## Material items" not in payload


BRIEF = """## 1. Snapshot
Revenue was ₹700 crore [A].

## 2. Bull case
- Revenue grew [A].

## 3. Bear case
- A tax demand of ₹22 crore is pending [B].
- Profit includes a one-off gain of ₹15 crore [A].
- The statutory auditor resigned [A].

## 4. Open questions
- None.

## 5. Sources
| ID | Publisher |
| A | Co | 40 |
"""


def test_verifier_flags_material_item_missing_from_the_brief():
    items = select_material_items(FACTS, TRIAGE)
    issues = check_material_items(BRIEF, items)
    assert len(issues) == 1
    assert "40" in issues[0]


def test_verifier_passes_when_every_material_item_appears():
    items = select_material_items(FACTS, TRIAGE)
    brief = BRIEF.replace("- None.", "- A ₹40 crore deposit with a promoter group company [A].")
    assert check_material_items(brief, items) == []


def test_shareholding_figures_are_not_related_party_items():
    # Found in a live run: "promoter group holding was 58%" was taken as a related-party item.
    facts = [
        _f(
            "A_9",
            "A",
            "promoter_group_holding",
            "58.2%",
            "Promoters & promoter group holding was 58.2%",
        ),
        _f("A_8", "A", "promoter_pledge", "4.1%", "Pledged promoter group shares were 4.1%"),
    ]
    assert select_material_items(facts, TRIAGE) == []


def test_promoter_group_transaction_is_a_related_party_item():
    facts = [
        _f(
            "A_7",
            "A",
            "advance",
            "12",
            "The company gave an advance of ₹12 crore to a promoter group firm",
        ),
    ]
    items = select_material_items(facts, TRIAGE)
    assert [i.category for i in items] == [MaterialCategory.RELATED_PARTY]
