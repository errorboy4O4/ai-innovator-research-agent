"""Facts that mean more when they are read together."""

import pytest
from factories import fact, triage

from research_agent import compare
from research_agent.compare import find_points, run_comparisons
from research_agent.llm import LLMError
from research_agent.materiality import MaterialCategory, MaterialItem
from research_agent.models import Point, VerifiedFact
from research_agent.verify import check_figures, check_one_offs, check_points
from research_agent.write import build_writer_payload


def _calcs(*facts):
    return {c.metric: c for c in run_comparisons(list(facts), {})}


def _money(metric, value, period="Q2 FY25", source="S1", **kwargs):
    return fact(source, metric, value, period=period, **kwargs)


# --- a change that nobody reported -----------------------------------------------------


def test_a_change_over_the_year_is_worked_out():
    calcs = _calcs(
        fact("S1", "paint_sold", "880", "tonnes"),
        fact("S1", "paint_sold", "1,000", "tonnes", period="Q2 FY24"),
    )
    (calc,) = calcs.values()
    assert calc.value == "-12.0%"
    assert "1,000 tonnes" in calc.statement and "880 tonnes" in calc.statement
    assert "fell 12.0%" in calc.statement


@pytest.mark.parametrize(
    "facts",
    [
        # Already reported.
        [_money("revenue", "500"), _money("revenue", "400", "Q2 FY24"),
         fact("S1", "revenue_growth_yoy", "25", "%", statement="Revenue grew 25%")],
        # Not a year apart.
        [_money("inventory", "500"), _money("inventory", "400", "Q1 FY25")],
        # A percentage of a percentage would confuse.
        [fact("S1", "ebitda_margin", "12", "%"),
         fact("S1", "ebitda_margin", "10", "%", period="Q2 FY24")],
        # A loss has no growth rate.
        [_money("profit_after_tax", "-5"), _money("profit_after_tax", "4", "Q2 FY24")],
        [_money("revenue", "500"), _money("revenue", "400", "Q2 FY24", entity="Kerala")],
    ],
)  # fmt: skip
def test_no_change_is_given_where_it_would_mislead(facts):
    assert _calcs(*facts) == {}


# --- a target and the distance left ----------------------------------------------------

TARGET = [
    _money("revenue_target", "1,200", "FY25"),
    _money("revenue", "500", "H1 FY25"),
    _money("revenue", "400", "H1 FY24"),
    _money("revenue", "900", "FY24"),
]


def test_what_a_target_needs_from_the_rest_of_the_year():
    calc = _calcs(*TARGET)["revenue_target_needs"]
    assert calc.value == "40.0%"  # (1200 - 500) / (900 - 400) - 1
    assert "₹700 crore" in calc.statement and "₹500 crore" in calc.statement


def test_the_longest_part_of_the_year_is_used():
    calc = _calcs(
        *TARGET, _money("revenue", "800", "9M FY25"), _money("revenue", "650", "9M FY24")
    )["revenue_target_needs"]
    assert calc.value == "60.0%"  # 400 / 250 - 1


@pytest.mark.parametrize("missing", range(4))
def test_a_target_needs_every_input(missing):
    facts = [f for i, f in enumerate(TARGET) if i != missing]
    assert "revenue_target_needs" not in _calcs(*facts)


def test_a_target_already_met_is_not_worked_out():
    facts = [_money("revenue_target", "450", "FY25"), *TARGET[1:]]
    assert "revenue_target_needs" not in _calcs(*facts)


# --- results without a one-off item ----------------------------------------------------


def _one_off(value, statement, period="Q2 FY25", metric="land_sale_gain"):
    return _money(metric, value, period, statement=statement, flag="one_off_item")


def test_profit_without_a_one_off_gain():
    calc = _calcs(
        _money("profit_after_tax", "70"),
        _money("profit_after_tax", "60", "Q2 FY24"),
        _one_off("16", "Profit includes a gain of ₹16 crore, net of tax, on the sale of land"),
    )["profit_after_tax_without_one_offs"]
    assert calc.value == "-10.0%"  # 54 against 60
    assert "₹54 crore" in calc.statement and "₹60 crore" in calc.statement


@pytest.mark.parametrize("value", ["20", "16"])
def test_the_amount_after_tax_is_used_when_two_are_given(value):
    both = "Profit includes a gain of ₹20 crore (₹16 crore net of tax) on the sale of land"
    calc = _calcs(
        _money("profit_after_tax", "70"),
        _money("profit_after_tax", "60", "Q2 FY24"),
        _one_off(value, both),
    )["profit_after_tax_without_one_offs"]
    assert calc.value == "-10.0%"  # 54 against 60, not 50


def test_nothing_is_worked_out_if_the_amount_after_tax_is_unclear():
    text = "A gain of ₹20 crore was made net of tax and ₹16 crore was spent"
    facts = [_money("profit_after_tax", "70"), _money("profit_after_tax", "60", "Q2 FY24")]
    assert "profit_after_tax_without_one_offs" not in _calcs(*facts, _one_off("20", text))


def test_last_years_item_is_taken_out_too():
    text = "Cost of materials is after stock gains of ₹{} crore"
    calc = _calcs(
        _money("ebitda", "100"),
        _money("ebitda", "80", "Q2 FY24"),
        _one_off("30", text.format(30), metric="stock_gain"),
        _one_off("5", text.format(5), "Q2 FY24", metric="stock_gain"),
    )["ebitda_without_one_offs"]
    assert calc.value == "-6.7%"  # 70 against 75


def test_a_one_off_charge_is_added_back():
    calc = _calcs(
        _money("profit_before_tax", "50"),
        _money("profit_before_tax", "60", "Q2 FY24"),
        _one_off("16", "An exceptional pre-tax loss of ₹16 crore on a closed plant"),
    )["profit_before_tax_without_one_offs"]
    assert calc.value == "+10.0%"


def test_a_one_time_receipt_is_a_gain_and_the_reported_result_is_named():
    calc = _calcs(
        _money("profit_before_tax", "74"),
        _money("profit_before_tax", "56", "Q2 FY24"),
        _one_off("21", "Profit before tax includes a one-time insurance receipt of ₹21 crore"),
    )["profit_before_tax_without_one_offs"]
    assert calc.value == "-5.4%"  # 53 against 56
    assert "₹74 crore" in calc.statement


@pytest.mark.parametrize(
    "item",
    [
        # It is not clear which way the item went.
        _one_off("16", "A loss of ₹16 crore, net of tax, after a tax credit"),
        _one_off("16", "An expense of ₹16 crore, net of tax, was offset by a gain"),
        _one_off("16", "A gain on the sale of land is expected next year"),  # no basis given
        _one_off("16", "Gain of ₹16 crore, net of tax", "Q1 FY25"),  # another quarter
        _money("gain", "16", statement="A gain of ₹16 crore, net of tax", entity="Kerala",
               flag="one_off_item"),
    ],
)  # fmt: skip
def test_no_adjustment_without_a_clear_basis(item):
    facts = [_money("profit_after_tax", "70"), _money("profit_after_tax", "60", "Q2 FY24"), item]
    assert not any("without" in name for name in _calcs(*facts))


# --- points chosen by the model, checked by code ---------------------------------------

FACTS = [
    fact("S1", "revenue_growth_yoy", "12", "%", statement="Revenue grew 12%", fact_id="a"),
    fact("S2", "sales_growth", "20", "%", statement="Industry sales grew 20%", fact_id="b"),
    fact("S3", "hype", "50", "%", statement="Will rise 50%", fact_id="c",
         fact_type="promotional_claim"),
    fact("S1", "ebitda", "9", fact_id="d"),
]  # fmt: skip
FACTS[1].entity = "the industry"
VERIFIED = [VerifiedFact(fact=f, preferred=f.fact_id != "d") for f in FACTS]
CALC = fact("S1", "tonnes_change", "-4.0%", "%", statement="Tonnes fell 4.0%", fact_id="CALC_x")
GOOD = {"facts": ["a", "b"], "point": "Revenue grew 12%, slower than the industry's 20%."}


def _points(monkeypatch, *points, reply=None):
    seen = []

    def call(_system, payload, **_kwargs):
        seen.append(payload)
        if isinstance(reply, Exception):
            raise reply
        return reply if reply is not None else {"points": list(points)}

    monkeypatch.setattr(compare, "call_llm_json", call)
    return find_points(VERIFIED, [CALC]), seen[0]


def test_a_point_keeps_its_facts_and_sources(monkeypatch):
    (point,), payload = _points(monkeypatch, GOOD)
    assert not point.is_risk
    assert point.text == GOOD["point"]
    assert point.fact_ids == ["a", "b"] and point.source_ids == ["S1", "S2"]
    assert "Industry sales grew 20%" in payload and "the industry" in payload
    assert "50%" not in payload  # promotional
    assert "ebitda" not in payload  # replaced by another figure


def test_a_risk_is_marked(monkeypatch):
    (point,), _ = _points(monkeypatch, {**GOOD, "side": "Risk"})
    assert point.is_risk


def test_a_calculation_can_be_used(monkeypatch):
    (point,), _ = _points(
        monkeypatch,
        {"facts": ["a", "CALC_x"], "point": "Revenue grew 12% but tonnes sold fell 4.0%."},
    )
    assert point.fact_ids == ["a", "CALC_x"]


@pytest.mark.parametrize(
    "bad",
    [
        {"facts": ["a"], "point": "Revenue grew 12%."},
        {"facts": ["a", "a"], "point": "Revenue grew 12%."},
        {"facts": ["a", "zz"], "point": "Revenue grew 12%."},
        {"facts": ["a", "b"], "point": "Revenue grew 12%, 8 percentage points less than others."},
        {"facts": ["a", "CALC_x"], "point": "Revenue grew 12%, and 20% of staff left."},
        {"facts": ["a", "b"], "point": "A strong buy: revenue grew 12% against 20%."},
        {"facts": ["a", "b"], "point": ""},
        {"facts": "a", "point": "Revenue grew 12%."},
        "text",
    ],
)
def test_a_point_that_does_not_hold_up_is_dropped(monkeypatch, bad):
    points, _ = _points(monkeypatch, bad, GOOD)
    assert [p.text for p in points] == [GOOD["point"]]


def test_a_fact_that_the_model_forgot_to_name_is_added(monkeypatch):
    text = "Revenue grew 12% and tonnes fell 4.0%, while industry sales grew 20%."
    (point,), _ = _points(monkeypatch, {"facts": ["a", "CALC_x"], "point": text})
    assert point.fact_ids == ["a", "CALC_x", "b"] and point.source_ids == ["S1", "S2"]


@pytest.mark.parametrize("reply", [LLMError("quota"), [], "text", {"points": None}])
def test_the_brief_is_still_written_if_the_step_fails(monkeypatch, reply):
    points, _ = _points(monkeypatch, reply=reply)
    assert points == []


POINT = Point(text=GOOD["point"], fact_ids=["a", "b"], source_ids=["S1", "S2"])


def test_the_writer_gets_the_points():
    payload = build_writer_payload(
        "X", "1 Dec 2024", [triage("S1")], [], [], [], [], points=[POINT]
    )
    section = payload.split("## Facts to read together")[1].split("\n## ")[0]
    assert f"- {GOOD['point']} [S1, S2]" in section


def test_the_writer_is_not_given_the_category_as_a_description():
    bills = fact("S1", "supplier_bills", "310", statement="Banks paid supplier bills")
    item = MaterialItem(fact=bills, category=MaterialCategory.CONTINGENT_LIABILITY)
    payload = build_writer_payload("X", "1 Dec 2024", [triage("S1")], [], [], [], [], [item])
    assert "Banks paid supplier bills" in payload
    assert "contingent" not in payload.lower()


@pytest.mark.parametrize(
    "line, found",
    [
        ("Revenue grew 12% [S1], less than the 20% of the industry [S2].", True),
        ("Revenue grew 12% [S1]. The industry grew 20% [S2].", True),
        ("Revenue grew 12% [S1].\n- The industry grew 20% [S2].", False),
        ("Revenue grew 12% [S1].", False),
    ],
)
def test_the_facts_of_a_point_must_stand_together(line, found):
    brief = f"## 2. Bull case\n- a [S1]\n## 3. Bear case\n- {line}\n## 4. Open questions\n- x\n"
    assert (check_points(brief, [POINT]) == []) is found


def test_a_risk_does_not_belong_in_the_bull_case():
    risk = POINT.model_copy(update={"is_risk": True})
    line = "Revenue grew 12% [S1], less than the 20% of the industry [S2]."
    assert check_points(_brief(bear=line), [risk]) == []
    (issue,) = check_points(_brief(bull=line), [risk])
    assert "not in the Bull case" in issue
    assert check_points(_brief(bull=line), [POINT]) == []
    payload = build_writer_payload("X", "1 Dec 2024", [triage("S1")], [], [], [], [], points=[risk])
    assert "(not for the Bull case)" in payload


def test_a_point_without_figures_is_found_by_its_sources():
    point = Point(text="The plan changed after the vote.", fact_ids=["x", "y"],
                  source_ids=["S1", "S2"])  # fmt: skip
    brief = "## 3. Bear case\n- The plan was changed after the vote [S1, S2].\n"
    assert check_points(brief, [point]) == []
    assert len(check_points(brief.replace(", S2", ""), [point])) == 1


# --- the brief must use the sums correctly ---------------------------------------------

PROFIT = [
    _money("profit_before_tax", "74"),
    _money("profit_before_tax", "56", "Q2 FY24"),
    _money("profit_after_tax", "55"),
    _one_off("21", "Profit before tax includes a one-time insurance receipt of ₹21 crore"),
]
ADJUSTED = "Without the one-off receipt, profit before tax fell 5.4% to ₹53 crore"


def _brief(bull="a [S1]", bear="b [S1]"):
    return f"## 2. Bull case\n- {bull}\n## 3. Bear case\n- {bear}\n## 4. Open questions\n- x\n"


def _figures(bear):
    checked = [VerifiedFact(fact=f, preferred=True) for f in PROFIT]
    return check_figures(_brief(bear=bear), checked, run_comparisons(PROFIT, {}))


def test_the_amount_that_a_sum_gives_may_be_used_with_the_label():
    assert _figures(f"{ADJUSTED} (our calculation) [S1].") == []
    assert any("must be labelled" in i for i in _figures(f"{ADJUSTED} [S1]."))


@pytest.mark.parametrize(
    "bull, wrong",
    [
        ("Profit before tax rose 32% to ₹74 crore [S1].", True),
        ("Profit after tax grew 31% to ₹55 crore [S1].", True),
        ("PAT increased to ₹55 crore [S1].", True),
        ("Profit before tax rose 32%, helped by a one-time receipt of ₹21 crore [S1].", False),
        ("Profit rose 32%, but fell 5.4% without the one-off item (our calculation) [S1].", False),
        ("Revenue grew 18% [S1].", False),
    ],
)
def test_growth_from_a_one_off_gain_is_not_given_as_a_strength(bull, wrong):
    issues = check_one_offs(_brief(bull), run_comparisons(PROFIT, {}))
    assert bool(issues) is wrong


def test_growth_that_remains_without_the_gain_may_be_a_strength():
    calcs = run_comparisons([_money("profit_before_tax", "90"), *PROFIT[1:]], {})
    assert check_one_offs(_brief("Profit before tax rose 61% [S1]."), calcs) == []
