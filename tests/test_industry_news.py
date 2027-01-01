"""News about the whole industry is used, as such, even if it does not name the company."""

import pytest
from factories import clean_document, fact
from factories import triage as triage_result

from research_agent import extract
from research_agent import triage as triage_module
from research_agent.extract import extract_all
from research_agent.models import Usability
from research_agent.reconcile import reconcile
from research_agent.triage import triage_all
from research_agent.write import _format_triage_table

FILING = clean_document(
    "Zenora Paints Ltd (NSE: ZENORA) makes paints. Revenue grew 12% in Q2 FY25.", doc_id="S1"
)
RULE = "Paint makers must cut lead to 90 ppm from April 2025, the ministry said."
REPLY = {
    "entity_match": False,
    "scope": "industry",
    "source_class": "news",
    "reliability": "medium",
    "usable": "limited",
    "reason": "New rule for all paint makers",
    "entity_note": "",
}


def _news(body=RULE, **kwargs):
    return clean_document(body, doc_id="S2", source="Trade Paper", doc_type="news", **kwargs)


def _triage(monkeypatch, doc, **changes):
    def reply(_system, payload, **_kwargs):
        if "Document ID: S1" in payload:
            return {**REPLY, "entity_match": True, "scope": "company", "usable": "full"}
        return {**REPLY, **changes}

    monkeypatch.setattr(triage_module, "call_llm_json", reply)
    return triage_all([FILING, doc], "ZENORA")


def test_industry_news_is_used_with_caution(monkeypatch):
    result = _triage(monkeypatch, _news())[1]
    assert result.is_industry and not result.entity_match
    assert result.usable == Usability.LIMITED


@pytest.mark.parametrize(
    "changes",
    [{"scope": "other"}, {"scope": ""}, {"scope": "company"}, {"scope": None}],
)
def test_other_documents_that_do_not_match_are_still_excluded(monkeypatch, changes):
    result = _triage(monkeypatch, _news(), **changes)[1]
    assert result.usable == Usability.EXCLUDED and not result.is_industry


def test_an_article_about_a_company_with_a_similar_name_is_not_industry_news(monkeypatch):
    doc = _news("Zenora Cable Network was fined. Zenora Cable Network runs a local TV service.")
    assert _triage(monkeypatch, doc)[1].usable == Usability.EXCLUDED


def test_a_named_rival_is_not_industry_news(monkeypatch):
    doc = _news("Kolvira Coatings Ltd was fined. Kolvira Coatings Ltd will appeal the order.")
    assert _triage(monkeypatch, doc)[1].usable == Usability.EXCLUDED


def test_promotional_posts_are_not_industry_news(monkeypatch):
    doc = clean_document("Paint stocks will fly!", doc_id="S2", doc_type="blog post")
    assert _triage(monkeypatch, doc)[1].usable == Usability.EXCLUDED


def test_a_filing_is_never_industry_news(monkeypatch):
    doc = clean_document("Results were good.", doc_id="S2", doc_type="official exchange filing")
    assert not _triage(monkeypatch, doc)[1].is_industry


def _industry():
    return triage_result("S2", "news").model_copy(
        update={"entity_match": False, "is_industry": True, "usable": Usability.LIMITED}
    )


def test_its_figures_belong_to_the_industry(monkeypatch):
    replies = {
        "S1": [{"metric": "revenue_growth_yoy", "value": "12", "unit": "%", "period": "Q2 FY25",
                "statement": "Revenue grew 12%", "quote": "Revenue grew 12% in Q2 FY25"}],
        "S2": [{"metric": "revenue_growth_yoy", "value": "20", "unit": "%", "period": "Q2 FY25",
                "statement": "Revenue grew 20%", "quote": "Sales of paint makers grew 20%"}],
    }  # fmt: skip

    def reply(_system, payload, **_kwargs):
        return replies["S1" if "Document ID: S1" in payload else "S2"]

    monkeypatch.setattr(extract, "call_llm_json", reply)
    sources = [triage_result("S1"), _industry()]
    docs = [FILING, _news("Sales of paint makers grew 20% in Q2 FY25.")]
    facts, dropped = extract_all(docs, sources, "ZENORA")
    assert dropped == 0
    assert [f.entity for f in facts] == ["", "the industry"]
    _, conflicts, _ = reconcile(facts, sources)
    assert conflicts == []


def test_an_industry_figure_in_a_company_document_is_kept_apart(monkeypatch):
    from research_agent.entities import assign_entities

    facts = [
        fact("S1", "sales_growth", "34", "%", statement="Sales of paint makers grew 34%"),
        fact("S1", "revenue_growth", "12", "%", statement="Revenue grew 12%"),
    ]
    facts[0].entity = "Industry"
    assign_entities(facts, [FILING], "Zenora Paints Ltd")
    assert [f.entity for f in facts] == ["the industry", ""]


def test_the_writer_is_told_that_it_is_industry_news():
    table = _format_triage_table([_industry()], [_news()])
    assert "industry news; does not name the company" in table
