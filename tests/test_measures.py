"""A source that leaves out the word "adjusted" is not contradicting the reported figure.

Bug: a broker's "EBITDA margin 14%" was reported as a conflict with the reported 12%,
although the filing itself gives 14% as the adjusted margin. Synthetic data.
"""

from factories import fact, triage

from research_agent.reconcile import reconcile
from research_agent.write import build_writer_payload

SOURCES = [triage("S1"), triage("S2", "third_party"), triage("S3", "news")]
REPORTED = fact("S1", "ebitda_margin", "12.0", "%", fact_id="REP")
ADJUSTED = fact("S1", "adjusted_ebitda_margin", "14.2", "%", fact_id="ADJ")
UNLABELLED = fact("S2", "ebitda_margin", "14.2", "%", fact_id="BROKER")


def _by_id(verified):
    return {v.fact.fact_id: v for v in verified}


def _payload(facts):
    verified, conflicts, calcs = reconcile(facts, SOURCES)
    return build_writer_payload("ZENITH", "1 Dec 2024", SOURCES, verified, conflicts, calcs, [])


def test_unlabelled_adjusted_figure_is_a_different_measure_not_a_conflict():
    verified, conflicts, _ = reconcile([UNLABELLED, REPORTED, ADJUSTED], SOURCES)
    (record,) = conflicts
    assert record.different_measures
    assert record.preferred_fact_id == "REP"
    assert "14.2% from S2 is the adjusted figure" in record.resolution
    assert "Higher-ranked" not in record.resolution
    assert _by_id(verified)["REP"].preferred and _by_id(verified)["ADJ"].preferred
    assert not _by_id(verified)["BROKER"].preferred


def test_writer_sees_two_measures_and_no_conflict():
    payload = _payload([UNLABELLED, REPORTED, ADJUSTED])
    conflicts = payload.split("## Conflicts detected\n")[1].split("## ")[0]
    assert conflicts.strip() == "No conflicts detected."
    measures = payload.split("## Different measures")[1].split("\n## ")[0]
    assert "12.0%" in measures and "14.2%" in measures and "adjusted" in measures
    # The broker's figure was not corrected or replaced by anyone.
    superseded = payload.split("## Superseded facts")[1].split("\n## ")[0]
    assert "14.2%" not in superseded


def test_a_figure_that_matches_neither_measure_is_still_a_conflict():
    other = fact("S3", "ebitda_margin", "9.0", "%", fact_id="NEWS")
    _, conflicts, _ = reconcile([UNLABELLED, REPORTED, ADJUSTED, other], SOURCES)
    (record,) = conflicts
    assert not record.different_measures
    assert "9.0%" not in record.resolution.split("different measure")[0]
    assert "is the adjusted figure" in record.resolution
    assert "Higher-ranked source (S1" in record.resolution


def test_without_an_adjusted_figure_in_the_pack_it_stays_a_conflict():
    _, conflicts, _ = reconcile([UNLABELLED, REPORTED], SOURCES)
    assert not conflicts[0].different_measures


def test_the_adjusted_figure_of_another_period_does_not_count():
    old = fact("S1", "adjusted_ebitda_margin", "14.2", "%", "Q2 FY24")
    _, conflicts, _ = reconcile([UNLABELLED, REPORTED, old], SOURCES)
    assert not conflicts[0].different_measures


def test_a_weaker_source_cannot_relabel_a_filing():
    facts = [
        fact("S1", "ebitda", "120", fact_id="FILING"),
        fact("S3", "adjusted_ebitda", "120"),
        fact("S2", "ebitda", "100", fact_id="BROKER"),
    ]
    _, conflicts, _ = reconcile(facts, SOURCES)
    assert not conflicts[0].different_measures
    assert conflicts[0].preferred_fact_id == "FILING"


def test_a_rounded_figure_that_fits_both_measures_is_not_relabelled():
    facts = [
        fact("S2", "ebitda_margin", "12", "%", fact_id="BROKER"),
        fact("S1", "ebitda_margin", "11.8", "%", fact_id="REP"),
        fact("S1", "adjusted_ebitda_margin", "12.3", "%"),
        fact("S3", "ebitda_margin", "9.0", "%"),
    ]
    _, conflicts, _ = reconcile(facts, SOURCES)
    assert "is the adjusted figure" not in conflicts[0].resolution


def test_margin_check_uses_the_reported_margin():
    facts = [
        fact("S1", "revenue", "400"),
        fact("S1", "ebitda", "48"),
        UNLABELLED,
        REPORTED,
        ADJUSTED,
    ]
    _, _, calcs = reconcile(facts, SOURCES)
    assert [c.statement.split(", ")[1] for c in calcs] == ["which matches the reported 12.0%"]
