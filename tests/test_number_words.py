"""Numbers written as words in a source support the same number in digits.

Bug: "value 14 is not in the quote" for a quote that said "Fourteen", because only the
words up to twelve were known. Synthetic data.
"""

import pytest
from factories import clean_document, fact, triage

from research_agent import extract
from research_agent.extract import extract_facts
from research_agent.figures import worded_numbers
from research_agent.models import VerifiedFact
from research_agent.verify import check_figures


@pytest.mark.parametrize(
    "text, numbers",
    [
        ("Fourteen weavers left", {14}),
        ("seven percentage points", {7}),
        ("Twenty-five stores and forty two kiosks", {25, 42}),
        ("one hundred and twenty looms", {120}),
        ("three hundred looms and sixty mills", {300, 60}),
        ("one thousand two hundred and five staff", {1205}),
        ("twenty and thirty stores", {20, 30}),
        ("two, three and four", {2, 3, 4}),
        ("ninety per cent", {90}),
        ("zero tolerance", {0}),
        # Words that only contain a number word, or are not a count.
        ("The tenant often weighs nineteenth-century looms", set()),
        ("hundreds of stores and a thousand reasons", set()),
        ("", set()),
    ],
)
def test_worded_numbers(text, numbers):
    assert worded_numbers(text) == numbers


def _extract(monkeypatch, value, quote, body=None):
    item = {
        "metric": "departures", "value": value, "unit": "people", "period": "Oct 2024",
        "fact_type": "third_party_report", "statement": "People left", "quote": quote,
    }  # fmt: skip
    monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: [item])
    return extract_facts(clean_document(body or quote), triage("S1"))[0]


@pytest.mark.parametrize(
    "value, quote",
    [
        ("14", "Fourteen weavers from the same mill have moved with him."),
        ("25", "Twenty-five stores were closed in October."),
        ("120", "One hundred and twenty looms were sold."),
    ],
)
def test_fact_with_a_worded_number_is_kept(monkeypatch, value, quote):
    assert len(_extract(monkeypatch, value, quote)) == 1


@pytest.mark.parametrize(
    "value, quote",
    [
        ("15", "Fourteen weavers from the same mill have moved with him."),
        ("5", "Twenty-five stores were closed in October."),
        ("20", "Twenty-five stores were closed in October."),
        ("100", "One hundred and twenty looms were sold."),
    ],
)
def test_fact_with_the_wrong_number_is_still_dropped(monkeypatch, value, quote):
    assert _extract(monkeypatch, value, quote) == []


def test_brief_may_write_a_worded_number_in_digits():
    f = fact("S1", "departures", "Forty-five", "weavers", quote="Forty-five weavers have left")
    brief = "## 3. Bear case\n- {} weavers have left [S1].\n\n## 4. Open questions\n- None.\n"
    facts = [VerifiedFact(fact=f, preferred=True)]
    assert check_figures(brief.format("45"), facts, []) == []
    assert len(check_figures(brief.format("54"), facts, [])) == 1


def test_worded_amount_keeps_its_scale(monkeypatch):
    def kept(unit):
        item = {
            "metric": "grant", "value": "25", "unit": unit, "period": "FY25",
            "fact_type": "reported_figure", "statement": "Grant", "quote": quote,
        }  # fmt: skip
        monkeypatch.setattr(extract, "call_llm_json", lambda *a, **k: [item])
        return len(extract_facts(clean_document(quote), triage("S1"))[0])

    quote = "It received a grant of twenty-five crore rupees."
    assert kept("₹ crore") == 1
    assert kept("₹ lakh") == 0
