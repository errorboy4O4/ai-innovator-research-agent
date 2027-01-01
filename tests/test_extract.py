"""Tests for extraction: a fact is kept only if its quote and its value are in the source."""

import pytest
from factories import clean_document, triage

from research_agent import extract
from research_agent.extract import _quote_matches
from research_agent.models import FactStatus, FactType

BODY = """Acme Widgets Ltd reported results.

| Particulars | Q2 FY25 | Q2 FY24 |
|---|---|---|
| **Revenue from operations** | 1,320 | 1,110 |
| Net profit | (71) | 64 |

Order book stood at ₹2,400 crore as of 30 September 2024, up from ₹1,900 crore a year ago.
Of the promoter holding, 12.5% is pledged. Management said it has \u201cno plans\u201d to sell.
Revenue grew 11.7% while debt fell sharply. Margins were down 90 basis points.
Capacity is 12 crore units. The April\u2013June quarter was weak. Cash was ₹\u00a0185 crore.
Some earlier figures have been restated.
"""


@pytest.mark.parametrize(
    "quote",
    [
        "Revenue from operations | 1,320 | 1,110",
        "| Net profit | (71) | 64 |",
        "Order book stood at ₹2,400 crore",
        "12.5% is pledged",
        'it has "no plans" to sell',
        "The April-June quarter was weak",
        "Cash was ₹185 crore",
        "Margins were down 90 basis points",
        "Order book stood at ₹2,400 crore as of 30 September 2024,\nup from ₹1,900 crore",
    ],
)
def test_real_quotes_match(quote):
    assert _quote_matches(quote, BODY)


@pytest.mark.parametrize(
    "quote",
    [
        # Figures swapped: every word is on the line, but the claim is false.
        "Order book stood at ₹1,900 crore as of 30 September 2024, up from ₹2,400 crore",
        "Revenue from operations | 1,110 | 1,320",
        "Revenue fell 11.7%",
        # Cut out of a longer number or word.
        "2.5% is pledged",
        "2 crore units",
        "Order book stood at ₹2,40",
        "Revenue grew 11",
        # A loss is not a profit.
        "Net profit | 71",
        "71",
        "",
        "a",
    ],
)
def test_false_quotes_are_rejected(quote):
    assert not _quote_matches(quote, BODY)


def _extract(monkeypatch, items):
    replies = iter([items, []])  # the second reading finds nothing
    monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: next(replies))
    return extract.extract_facts(clean_document(BODY), triage("S1"))


def _item(**changes):
    item = {
        "metric": "order_book",
        "value": "2,400",
        "unit": "₹ crore",
        "period": "30 September 2024",
        "fact_type": "reported_figure",
        "statement": "Order book was ₹2,400 crore",
        "quote": "Order book stood at ₹2,400 crore",
    }
    return {**item, **changes}


def test_value_must_be_in_the_quote(monkeypatch):
    facts, dropped = _extract(monkeypatch, [_item(value="24,000"), _item(value="240"), _item()])
    assert [f.value for f in facts] == ["2,400"]
    assert dropped == 2


def test_unit_must_not_contradict_the_quote(monkeypatch):
    facts, dropped = _extract(monkeypatch, [_item(unit="₹ lakh")])
    assert (facts, dropped) == ([], 1)


@pytest.mark.parametrize("value, kept", [("30 September 2024", 1), ("30 September 2025", 0)])
def test_a_date_must_have_the_year_in_the_quote(monkeypatch, value, kept):
    quote = "Order book stood at ₹2,400 crore as of 30 September 2024"
    facts, dropped = _extract(monkeypatch, [_item(value=value, unit="", quote=quote)])
    assert (len(facts), dropped) == (kept, 1 - kept)


def test_value_may_drop_the_sign_or_name_a_period(monkeypatch):
    items = [
        _item(value="-90", unit="bps", quote="Margins were down 90 basis points"),
        _item(value="weak in Q1 FY25", unit="", quote="The April-June quarter was weak"),
    ]
    facts, dropped = _extract(monkeypatch, items)
    assert (len(facts), dropped) == (2, 0)


@pytest.mark.parametrize(
    "change",
    [
        {"unit": None},
        {"period": None},
        {"metric": None},
        {"statement": None},
        {"fact_type": None},
        {"fact_type": "Reported_Figure"},
        {"fact_type": "something_new"},
    ],
)
def test_missing_or_odd_optional_field_does_not_lose_the_fact(monkeypatch, change):
    facts, dropped = _extract(monkeypatch, {"facts": [_item(**change)]})
    assert (len(facts), dropped) == (1, 0)


def test_model_cannot_label_its_output_as_our_calculation(monkeypatch):
    facts, _ = _extract(monkeypatch, [_item(fact_type="own_calculation")])
    assert facts[0].fact_type != FactType.OWN_CALCULATION


@pytest.mark.parametrize("word", ["superseded", "Restated", "corrected", "revised"])
def test_words_for_a_replaced_figure_mean_superseded(monkeypatch, word):
    facts, _ = _extract(monkeypatch, [_item(status=word)])
    assert facts[0].status == FactStatus.SUPERSEDED


def test_unreadable_entries_are_counted_as_dropped(monkeypatch):
    facts, dropped = _extract(monkeypatch, ["text", None, _item()])
    assert (len(facts), dropped) == (1, 2)


@pytest.mark.parametrize("reply", [None, {"facts": None}, {}, "text"])
def test_reply_without_facts_is_empty(monkeypatch, reply):
    assert _extract(monkeypatch, reply) == ([], 0)


def _status_of(monkeypatch, body, quote, value):
    reply = [{"metric": "days", "value": value, "quote": quote, "status": "superseded"}]
    monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: reply)
    facts, _ = extract.extract_facts(clean_document(body), triage("S1"))
    return facts[0].status


def test_a_prior_year_figure_is_not_a_corrected_one(monkeypatch):
    # The model marked last year's figure as replaced. Nothing in the document says so.
    body = "MD: Yes, receivable days increased from 60 to 75 over the last year."
    quote = "receivable days increased from 60 to 75"
    assert _status_of(monkeypatch, body, quote, "60") == FactStatus.CURRENT


@pytest.mark.parametrize(
    "notice",
    ["Corrigendum to the results.", "Figures have been restated.", "This replaces our release."],
)
def test_a_document_that_corrects_figures_can_mark_them_superseded(monkeypatch, notice):
    body = f"{notice} Receivable days | 60 | 75"
    assert _status_of(monkeypatch, body, "Receivable days | 60 | 75", "60") == FactStatus.SUPERSEDED
