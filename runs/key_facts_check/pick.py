"""Run only the step that picks key facts, on the facts saved in earlier runs.

Usage: python pick.py <run folder> [<run folder> ...]
One request per run, without retries; it stops at the first failure.
"""

import json
import logging
import sys
from pathlib import Path

from research_agent import key_facts, llm
from research_agent.materiality import find_material_items
from research_agent.models import TriageResult, VerifiedFact

llm.MAX_RETRIES, llm.MAX_JSON_RETRIES = 1, 0
logging.basicConfig(level=logging.WARNING)
OUT = Path(__file__).parent
ask = key_facts.call_llm_json
replies = []


def recorded(*args, **kwargs):
    replies.append(ask(*args, **kwargs))
    return replies[-1]


key_facts.call_llm_json = recorded
for folder in map(Path, sys.argv[1:]):
    trace = json.loads((folder / "trace.json").read_text(encoding="utf-8"))
    facts = [f.fact for f in (VerifiedFact(**x) for x in trace["facts"]) if f.preferred]
    triage = [TriageResult(**x) for x in trace["triage_results"]]
    before = len(replies)
    picks = key_facts.pick_key_facts(facts, triage)
    if len(replies) == before:
        sys.exit(f"{folder.name}: the request failed, stopping")
    chosen, left_out = find_material_items(facts, triage, picks)
    result = {
        "run": folder.name,
        "ticker": trace["ticker"],
        "model": llm.get_model_name(),
        "facts_shown": len(key_facts.usable_facts(facts, triage)),
        "reply": replies[-1],
        "picks": [f"{f.fact_id}: {f.statement}" for f in picks],
        "list": [f"{i.category.value}: {i.fact.statement}" for i in chosen],
        "left_out": [f"{i.category.value}: {i.fact.statement}" for i in left_out],
    }
    (OUT / f"{folder.name}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"\n== {folder.name} ({result['facts_shown']} facts)")
    print(json.dumps(result["reply"], ensure_ascii=False))
    for line in result["list"]:
        print("  -", line)
    for line in result["left_out"]:
        print("  left out:", line)
print("\nrequests:", len(replies))
