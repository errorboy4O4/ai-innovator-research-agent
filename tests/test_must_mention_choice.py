"""The list of items that a brief must mention is chosen by importance, not by keyword.

Bug: the list held a 99.97% vote on an auditor's pay and the limit of a contractual penalty,
and had no room or no category for facts that change how the company looks. Synthetic data.
"""

from datetime import date

import pytest
from factories import fact, triage

from research_agent import key_facts
from research_agent.llm import LLMError
from research_agent.materiality import MaterialCategory, MaterialItem, find_material_items
from research_agent.models import FactType
from research_agent.verify import check_material_items

SOURCES = [
    triage("S1", published=date(2024, 11, 5)),
    triage("S2", "third_party", published=date(2024, 11, 8)),
    triage("S3", "blog", reliability="low"),
]


def _f(statement, value="x", unit="", flag="", source="S1", **changes):
    return fact(source, "item", value, unit=unit, statement=statement, flag=flag, **changes)


def _chosen(*facts, picks=()):
    return [i.fact.statement for i in find_material_items(list(facts), SOURCES, list(picks))[0]]


# --- what has no place on the list ------------------------------------------------------


@pytest.mark.parametrize(
    "item",
    [
        _f("Votes for resolution 5 (Payment to the cost auditor) were 99.91%", "99.91", "%"),
        _f("Votes against resolution 5 (Payment to the cost auditor) were 0.09%", "0.09", "%"),
        _f("Remuneration of the secretarial auditor was approved", flag="auditor_event"),
        _f("The buyer is not related to the Company or its directors", flag="related_party"),
        _f("The lender is not a related party", flag="related_party"),
        _f(
            "Shares held by the promoter group were 2,40,00,000", "2,40,00,000", "shares"
        ).model_copy(update={"flag": "related_party"}),
        _f("Votes cast by promoters were 2,40,00,000", "2,40,00,000", "shares").model_copy(
            update={"flag": "related_party"}
        ),
        _f("Penalties for late delivery are limited to 3% of the order value", "3", "%"),
        _f("A penalty of 1% a week applies to delayed shipments", "1", "%"),
        _f("Kiln 2 stood idle for 60 days in 2019", "60", "days", "one_off_item", period="2019"),
        _f("The project cost of the Salem mill is ₹90 crore", "90", "₹ crore", "acquisition"),
        _f("₹20 crore had been spent on the Salem mill", "20", "₹ crore", "acquisition"),
        _f("Contracts for capital works not yet done were ₹70 crore", "70", "₹ crore").model_copy(
            update={"flag": "contingent_liability"}
        ),
        _f("Key risks for the company include poor rains", flag="contingent_liability"),
    ],
    ids=lambda f: f.statement[:45],
)
def test_routine_statement_is_not_an_item(item):
    assert _chosen(item) == []


@pytest.mark.parametrize(
    "item",
    [
        _f("The statutory auditor resigned on 2 October 2024", "2 October 2024"),
        _f("The cost auditor resigned over unpaid fees", flag="auditor_event"),
        _f("Votes against the loan to a promoter firm were 41%", "41", "%", "related_party"),
        _f("Promoters have pledged 30% of the shares held by them", "30", "%", "related_party"),
        _f("SEBI imposed a penalty of ₹2 crore for late disclosure", "2", "₹ crore"),
        _f("A fire in March 2024 destroyed stock worth ₹8 crore", "8", "₹ crore", "one_off_item"),
        _f("The company paid a penalty of ₹6 crore for late delivery", "6", "₹ crore"),
        _f(
            "A contractor's claim of ₹40 crore over capital works is in arbitration",
            "40",
            "₹ crore",
        ),
        _f("The auditor resigned after a dispute over the remuneration of the auditor"),
        _f("The auditors could not confirm that the borrower is not related to the promoters"),
        _f(
            "Profit includes a gain on the sale of land bought in 2009",
            "14",
            "₹ crore",
            "one_off_item",
        ),
        _f("The company bought Salem Mills for ₹90 crore", "90", "₹ crore", "acquisition"),
        _f("A guarantee of ₹15 crore was given for a joint venture", "15", "₹ crore").model_copy(
            update={"flag": "contingent_liability"}
        ),
    ],
    ids=lambda f: f.statement[:45],
)
def test_real_event_is_still_an_item(item):
    assert _chosen(item) == [item.statement]


OLD_LEASE = _f("The present lease of the Salem mill ends on 31 March 2025", "31 March 2025")


def test_agreement_that_has_been_renewed_does_not_end():
    renewed = _f("The renewed lease of the Salem mill starts on 1 April 2025", "1 April 2025")
    assert _chosen(OLD_LEASE, renewed) == []


@pytest.mark.parametrize(
    "other",
    [
        "The lease may be renewed for five years from 1 April 2025",
        "The lease has not been renewed beyond 1 April 2025",
        "The renewed licence for the quarry starts on 1 April 2025",
        "The renewed lease of the Erode mill starts on 1 April 2025",
    ],
)
def test_agreement_that_is_not_known_to_be_renewed_still_ends(other):
    assert OLD_LEASE.statement in _chosen(OLD_LEASE, _f(other, "1 April 2025"))


# --- what the model picks ----------------------------------------------------------------

LINING = _f("The kiln was last rebuilt in May 2012", "May 2012")
PRICE = _f("The new contract price is 12% lower", "12", "%")
DEMAND = _f("Received a tax demand order of ₹22 crore", "22", "₹ crore")


def test_picked_facts_join_the_list():
    assert _chosen(DEMAND, LINING, PRICE, picks=[PRICE, LINING]) == [
        DEMAND.statement,
        PRICE.statement,
        LINING.statement,
    ]


def test_picked_fact_is_not_listed_twice():
    again = _f("A tax demand order of ₹22 crore was received", "22", "₹ crore", source="S2")
    assert _chosen(DEMAND, again, picks=[DEMAND, again]) == [DEMAND.statement]


def _demands(count):
    places = "Salem Erode Karur Hosur Theni Dindigul Ooty Vellore Madurai Tiruppur".split()
    return [
        _f(
            f"Received a tax demand order of ₹{11 + 12 * n} crore for {place}", str(11 + 12 * n)
        ).model_copy(update={"unit": "₹ crore"})
        for n, place in enumerate(places[:count])
    ]


def _boilers(count):
    return [_f(f"Mill {n} needs a new boiler", f"{n}0", "%") for n in range(1, count + 1)]


@pytest.mark.parametrize("events", [0, 1, 7, 8, 10])
@pytest.mark.parametrize("picked", [0, 1, 4, 6])
def test_picks_never_push_out_what_the_rules_list(events, picked):
    demands, picks = _demands(events), _boilers(picked)
    alone, _ = find_material_items(demands + picks, SOURCES)
    chosen, left_out = find_material_items(demands + picks, SOURCES, picks)
    shown = [i.fact for i in chosen]
    assert [i.fact for i in alone] == [f for f in shown if f in demands]
    assert len(alone) == min(events, 8) and len(shown) <= 12
    assert len(shown) + len(left_out) == events + picked  # nothing is lost without a word


def test_least_important_picks_are_left_out_first():
    picks = _boilers(6)
    chosen, left_out = find_material_items(_demands(8) + picks, SOURCES, picks)
    assert [i.fact for i in chosen if i.category == MaterialCategory.KEY_FACT] == picks[:4]
    assert [i.fact for i in left_out] == picks[4:]


def test_pick_that_the_rules_had_no_room_for_is_listed():
    demands = _demands(10)
    chosen, left_out = find_material_items(demands, SOURCES, [demands[9]])
    assert demands[9] in [i.fact for i in chosen]
    assert [i.fact for i in left_out] == [demands[8]]


def _model(monkeypatch, reply):
    seen = []

    def call(_prompt, payload, **_):
        seen.append(payload)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(key_facts, "call_llm_json", call)
    return seen


def test_model_sees_only_facts_from_sources_it_may_use(monkeypatch):
    rumour = _f("The kiln has cracked", source="S3")
    claim = _f("The best mill in the world", fact_type=FactType.PROMOTIONAL_CLAIM)
    seen = _model(monkeypatch, {"facts": [{"id": f.fact_id} for f in (rumour, claim, PRICE)]})
    assert key_facts.pick_key_facts([rumour, claim, PRICE], SOURCES) == [PRICE]
    assert "cracked" not in seen[0] and "best mill" not in seen[0]


@pytest.mark.parametrize(
    "reply, expected",
    [
        ({"facts": [{"id": "P"}, {"id": "L"}, {"id": "P"}]}, ["P", "L"]),
        ([{"id": "L", "why": "old"}], ["L"]),
        ({"facts": ["P", "[L]"]}, ["P", "L"]),
        ({"facts": [{"id": "unknown"}, {"id": None}, 7, {"id": "P"}]}, ["P"]),
        ({"facts": "P"}, []),
        ({}, []),
        (LLMError("no reply"), []),
    ],
)
def test_any_reply_is_read_safely(monkeypatch, reply, expected):
    _model(monkeypatch, reply)
    facts = [
        PRICE.model_copy(update={"fact_id": "P"}),
        LINING.model_copy(update={"fact_id": "L"}),
    ]
    assert [f.fact_id for f in key_facts.pick_key_facts(facts, SOURCES)] == expected


def test_no_call_is_made_without_usable_facts(monkeypatch):
    seen = _model(monkeypatch, {"facts": []})
    assert key_facts.pick_key_facts([_f("The kiln has cracked", source="S3")], SOURCES) == []
    assert seen == []


# --- the check in the brief ---------------------------------------------------------------


@pytest.mark.parametrize(
    "item, line, ok",
    [
        (PRICE, "- The new contract cuts the price by 12% [S1].", True),
        (PRICE, "- The contract with the customer was signed again [S1].", False),
        (LINING, "- The kiln was last rebuilt in May 2012 [S1].", True),
        (LINING, "- The kiln makes 300 tonnes a day [S1].", False),
        (_f("A lining lasts 9 years", "9 years"), "- Linings wear out after 9 years [S1].", True),
        (_f("A lining lasts 9 years", "9 years"), "- Linings wear out [S1].", False),
        (_f("A lining lasts 9 years", "9", "years"), "- Linings have a 9-year life [S1].", True),
        (_f("A lining lasts 9 years", "9", "years"), "- There are 9 mills [S1].", False),
    ],
)
def test_picked_fact_must_be_in_the_brief(item, line, ok):
    brief = f"## 3. Bear case\n{line}\n"
    found = check_material_items(brief, [MaterialItem(item, MaterialCategory.KEY_FACT)])
    assert (found == []) is ok
