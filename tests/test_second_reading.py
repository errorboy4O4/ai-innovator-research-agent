"""A second reading asks for what the first one left out of a document.

Bug: the extractor returned the figures of a table row but not the date in its last column,
and no fact from sentences without figures. Synthetic data.
"""

import pytest
from factories import clean_document, triage

from research_agent import extract
from research_agent.llm import LLMError
from research_agent.models import SourceClass
from research_agent.passages import unquoted_passages

BODY = """# Annual report: extract

| Mill | Revenue (₹ crore) | Permit |
|---|---|---|
| Nandgaon | 212 | Ends 31 May 2029 |
| Sirpur | 140 | |
| Total | 352 | |

**Permits.** The Nandgaon permit cannot be
extended. Revenue was ₹352 crore in FY26, and 18% of it came from exports.

- Order book of ₹90 crore.
- The insurer does not pay for lost production.
"""
ROW = "| Nandgaon | 212 | Ends 31 May 2029 |"
FIGURES = ["Nandgaon | 212", "Sirpur | 140", "Total | 352", "Order book of ₹90 crore"]
REVENUE = "Revenue was ₹352 crore in FY26, and 18% of it came from exports"


def test_passages_that_no_quote_covers():
    left = unquoted_passages(BODY, [*FIGURES, REVENUE])
    assert [p.text for p in left] == [
        ROW,
        "**Permits.** The Nandgaon permit cannot be\nextended.",
        "- The insurer does not pay for lost production.",
    ]
    assert left[0].columns == "| Mill | Revenue (₹ crore) | Permit |"


def test_date_that_is_quoted_but_not_stated_is_still_unread():
    """Bug: the revenue fact quoted the whole row, so the date in it counted as read."""
    row = "Nandgaon | 212 | Ends 31 May 2029"
    quotes = [row, *FIGURES, REVENUE]
    said = ["Revenue was ₹212 crore in FY26", "", "", "", "", ""]
    left = unquoted_passages(BODY, quotes, said)
    assert left[0].text == ROW and left[0].dates == ("31 May 2029",)
    for statement in ("The permit ends on 31 May 2029", "The permit ends in May 2029"):
        left = unquoted_passages(BODY, [*quotes, row], [*said, statement])
        assert ROW not in [p.text for p in left]


def test_date_stated_from_another_passage_does_not_count():
    row = "Nandgaon | 212 | Ends 31 May 2029"
    left = unquoted_passages(BODY, [row, REVENUE], ["₹212 crore", "Revenue at 31 May 2029"])
    assert ROW in [p.text for p in left]


def test_half_quoted_sentence_is_a_passage():
    left = unquoted_passages(BODY, [*FIGURES, "Revenue was ₹352 crore in FY26"])
    assert "Revenue was ₹352 crore in FY26, and 18% of it came from exports." in [
        p.text for p in left
    ]


def test_quote_with_other_layout_or_over_two_sentences_covers():
    quotes = [
        "the nandgaon permit cannot be extended. Revenue was ₹352 crore in FY26, and 18% of it"
    ]
    texts = " ".join(p.text for p in unquoted_passages(BODY, [*quotes, "came from exports"]))
    assert "permit cannot" not in texts and "exports" not in texts


def test_headings_figures_and_short_remains_are_not_passages():
    table = "| A | B | C |\n|---|---|---|\n| Revenue | 12 | 14 |"
    body = f"# Results for the quarter\n\n{table}\n\nThank you all.\n"
    assert unquoted_passages(body, ["Revenue | 12"]) == []


def test_bold_line_of_its_own_is_a_heading():
    body = (
        "**Hospital laboratories that we operate**\n\n**Cover.** It does not pay for lost orders."
    )
    assert [p.text for p in unquoted_passages(body, [])] == [
        "**Cover.** It does not pay for lost orders."
    ]


def _item(value, quote, **changes):
    return {"metric": "m", "value": value, "quote": quote, "statement": quote, **changes}


def _run(monkeypatch, *replies, **kwargs):
    calls = []

    def reply(prompt, payload, temperature):
        calls.append((prompt, payload))
        answer = replies[min(len(calls), len(replies)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(extract, "call_llm_json", reply)
    return *extract.extract_facts(clean_document(BODY), triage("S1", **kwargs)), calls


FIRST = [_item("212", "Nandgaon | 212"), _item("352", REVENUE)]


def test_second_reading_adds_facts_from_the_passages(monkeypatch):
    second = [_item("31 May 2029", ROW), _item("not extendable", "permit cannot be extended")]
    facts, dropped, calls = _run(monkeypatch, FIRST, second)
    assert [f.value for f in facts] == ["212", "352", "31 May 2029", "not extendable"]
    assert len({f.fact_id for f in facts}) == 4
    assert dropped == 0
    assert "Ends 31 May 2029" in calls[1][1].split("</document>")[1]


def test_second_reading_is_told_which_date_is_unused(monkeypatch):
    first = [_item("212", "Nandgaon | 212 | Ends 31 May 2029", statement="Revenue was 212")]
    facts, _, calls = _run(monkeypatch, first, [_item("31 May 2029", ROW)])
    assert "not used yet: 31 May 2029" in calls[1][1]
    assert [f.value for f in facts] == ["212", "31 May 2029"]


def test_second_reading_cannot_repeat_a_statement_with_another_value(monkeypatch):
    """Bug: "not received" and "no letter received" were kept as two facts."""
    said = "The permit cannot be extended."
    first = [_item("no extension", "permit cannot", statement=said)]
    again = [_item("not possible", "The Nandgaon permit cannot be extended", statement=said[:-1])]
    facts, _, _ = _run(monkeypatch, first, again)
    assert [f.value for f in facts] == ["no extension"]


def test_second_reading_skips_what_the_terms_list_has(monkeypatch):
    first = {"terms": [_item("not extendable", "permit cannot be extended")], "facts": FIRST}
    facts, _, calls = _run(monkeypatch, first, {"terms": [_item("31 May 2029", ROW)], "facts": []})
    assert "cannot be" not in calls[1][1].split("<passages>")[1]
    assert sorted(f.value for f in facts) == ["212", "31 May 2029", "352", "not extendable"]
    assert len({f.fact_id for f in facts}) == 4


def test_second_reading_cannot_repeat_the_first(monkeypatch):
    facts, _, _ = _run(monkeypatch, FIRST, [*FIRST, _item("212", ROW)])
    assert [f.value for f in facts] == ["212", "352"]


def test_second_reading_is_checked_like_the_first(monkeypatch):
    second = [_item("June 2030", ROW), _item("x", "The permit was sold")]
    facts, dropped, _ = _run(monkeypatch, FIRST, second)
    assert (len(facts), dropped) == (2, 2)


def test_failed_second_reading_keeps_the_first(monkeypatch):
    facts, dropped, calls = _run(monkeypatch, FIRST, LLMError("no quota"))
    assert (len(facts), dropped, len(calls)) == (2, 0, 2)


def test_first_reading_still_fails_loudly(monkeypatch):
    with pytest.raises(LLMError):
        _run(monkeypatch, LLMError("no quota"))


@pytest.mark.parametrize("source_class", [SourceClass.BLOG.value, SourceClass.PROMOTIONAL.value])
def test_no_second_reading_of_weak_sources(monkeypatch, source_class):
    _, _, calls = _run(monkeypatch, FIRST, source_class=source_class)
    assert len(calls) == 1


def test_no_second_reading_when_nothing_is_left(monkeypatch):
    everything = [_item("212", line) for line in BODY.splitlines() if "212" in line]
    monkeypatch.setattr(extract, "unquoted_passages", lambda *a: [])
    _, _, calls = _run(monkeypatch, everything)
    assert len(calls) == 1
