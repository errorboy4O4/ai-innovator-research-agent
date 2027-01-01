"""Smaller bugs found by the second blind evaluation."""

import pytest
from factories import clean_document, fact, triage

from research_agent import extract
from research_agent.extract import extract_facts
from research_agent.materiality import (
    MaterialCategory,
    MaterialItem,
    categorise,
    select_material_items,
)
from research_agent.verify import check_internal_wording, check_material_items
from research_agent.write import clean_brief

# --- a bullet is not a minus sign ------------------------------------------------------


def _extract(monkeypatch, body, quote, value, unit="", statement="", metric="plants_opened"):
    reply = [{"metric": metric, "value": value, "unit": unit, "quote": quote,
              "statement": statement or f"{value} {unit}"}]  # fmt: skip
    monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: reply)
    return extract_facts(clean_document(body), triage("S1"))[0]


@pytest.mark.parametrize("mark", ["- ", "  - ", "– "])
def test_a_bullet_is_not_a_minus_sign(monkeypatch, mark):
    line = f"{mark}14 new plants opened in the year."
    assert _extract(monkeypatch, f"Highlights:\n\n{line}\n", line.strip(), "14")


@pytest.mark.parametrize(
    "body",
    ["Profit was -71 crore.", "| Profit | - 71 | 40 |", "Profit after tax: - ₹71 crore", "- 71"],
)
def test_a_real_minus_sign_is_still_noticed(monkeypatch, body):
    quote = body if len(body) > 6 else "- 71 crore"
    kept = _extract(
        monkeypatch, body if body == quote else quote, quote, "71", "₹ crore",
        statement="Profit after tax was ₹71 crore", metric="profit_after_tax",
    )  # fmt: skip
    assert kept == []


# --- a material item without a figure is found by its own words ------------------------

BRIEF = """# X

## 1. Snapshot
a [S1]

## 2. Bull case
b [S1]

## 3. Bear case
- {bear}

## 4. Open questions
- {open}

## 5. Sources
"""


def _item(statement, category=MaterialCategory.REGULATORY_ACTION):
    made = fact("S1", "approval", "not sought", "", statement=statement)
    return MaterialItem(fact=made, category=category)


def _missing(item, bear="c [S1]", open_="d [S1]"):
    return check_material_items(BRIEF.format(bear=bear, open=open_), [item])


APPROVAL = "Lender consent for the change of use has not been requested"


@pytest.mark.parametrize(
    "line",
    [
        "Lender consent for the change of use has not been requested [S1].",
        "The company has not requested consent from its lender for the change of use [S1].",
    ],
)
def test_an_item_stated_in_its_own_words_is_found(line):
    assert _missing(_item(APPROVAL), open_=line) == []


@pytest.mark.parametrize(
    "line",
    [
        "The lender reduced the interest rate [S1].",
        "Lender consent for the change of use has not been requested [S2].",
        "Lender consent has been received [S1].",
    ],
)
def test_an_item_that_is_not_there_is_still_missing(line):
    assert len(_missing(_item(APPROVAL), open_=line)) == 1


@pytest.mark.parametrize(
    "line, missing",
    [("A gain of ₹20 crore [S1].", 0), ("A gain of ₹16 crore [S1].", 0), ("₹36 crore [S1].", 1)],
)
def test_a_gain_before_and_after_tax_is_one_item(line, missing):
    quote = "Profit includes a gain of ₹20 crore (₹16 crore net of tax) on land"
    gain = fact("S1", "gain", "16", statement="Gain of ₹16 crore net of tax", quote=quote)
    item = MaterialItem(fact=gain, category=MaterialCategory.ONE_OFF_ITEM)
    assert len(_missing(item, bear=line)) == missing


# --- a label is overruled when the words describe ordinary business -------------------


@pytest.mark.parametrize(
    "flag, statement, expected",
    [
        ("related_party", "Sales to dealers were ₹210 crore", None),
        ("related_party", "Rent paid to the chairman's family was ₹3 crore", "related_party"),
        ("related_party", "The deposit earns 9% interest", "related_party"),
        ("related_party", "Sales to an associate company were ₹40 crore", "related_party"),
        ("related_party", "Supplies from Kestrel Realty cost ₹9 crore", "related_party"),
        ("acquisition", "25,00,000 shares were allotted through a rights issue", None),
        ("acquisition", "The company bought a 60% stake in a resin maker", "acquisition"),
        (
            "acquisition",
            "The business added ₹30 crore to revenue after its purchase",
            "acquisition",
        ),
        ("one_off_item", "Stock gains of ₹18 crore were credited to costs", "one_off_item"),
    ],
)
def test_a_flag_is_overruled_only_by_ordinary_business(flag, statement, expected):
    found = categorise(fact("S1", "amount", "1", statement=statement, flag=flag))
    assert (found.value if found else None) == expected


def test_a_wrong_flag_does_not_hide_the_right_category():
    wrong = fact(
        "S1", "x", "5", statement="A penalty of ₹5 crore: shares issued late", flag="acquisition"
    )
    assert categorise(wrong) == MaterialCategory.REGULATORY_ACTION
    assert len(select_material_items([wrong], [triage("S1")])) == 1


# --- working labels do not reach the reader --------------------------------------------


def test_section_labels_are_removed_from_bullets():
    text = BRIEF.format(bear="Material item: A tax demand is pending [S1].", open="d")
    assert "- A tax demand is pending [S1]." in clean_brief(text)


@pytest.mark.parametrize(
    "line",
    [
        "- Revenue differs between S1 (₹5 crore) and S2 (preferred at ₹4 crore) [S1, S2].",
        "- The verified fact table does not give the share price.",
        "- This is listed as a material item [S1].",
    ],
)
def test_working_labels_are_reported(line):
    assert check_internal_wording(BRIEF.format(bear="c", open=line[2:]))


@pytest.mark.parametrize(
    "line",
    [
        "The filing's figure was preferred over the news report [S1, S2].",
        "Preference shares of ₹20 crore were issued [S1].",
        "The price of raw material items rose [S1].",
    ],
)
def test_ordinary_words_are_not(line):
    assert check_internal_wording(BRIEF.format(bear="c", open=line)) == []
