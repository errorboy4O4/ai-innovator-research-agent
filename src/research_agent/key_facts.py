"""Ask the model which facts a brief must not leave out.

Keywords find a tax demand or an auditor's resignation. They cannot tell that a price cut or
the age of a machine matters more to this company. A model picks such facts from the table;
it returns only their IDs, so it cannot change or invent one.
"""

from __future__ import annotations

import logging

from .compare import fact_line
from .config import PROMPTS_DIR, TEMPERATURE
from .llm import LLMError, call_llm_json
from .materiality import usable_facts
from .models import ExtractedFact, TriageResult
from .sanitize import one_line

logger = logging.getLogger(__name__)

MAX_PICKS = 6


def pick_key_facts(
    facts: list[ExtractedFact], triage_results: list[TriageResult]
) -> list[ExtractedFact]:
    """The model's picks, most important first. Without them the brief is only plainer, so a
    failure here does not stop the run."""
    by_id = {f.fact_id: f for f in usable_facts(facts, triage_results)}
    if not by_id:
        return []
    prompt = (PROMPTS_DIR / "select.md").read_text(encoding="utf-8")
    lines = "\n".join(map(fact_line, by_id.values()))
    try:
        reply = call_llm_json(
            prompt, f"<source_data>\n{lines}\n</source_data>", temperature=TEMPERATURE["select"]
        )
    except LLMError as e:
        logger.warning("The model did not pick key facts: %s", e)
        return []
    entries = reply.get("facts") if isinstance(reply, dict) else reply
    picks: dict[str, ExtractedFact] = {}
    for entry in entries if isinstance(entries, list) else []:
        pick = entry if isinstance(entry, dict) else {"id": entry}
        fact = by_id.get(str(pick.get("id")).strip().strip("[]"))
        if fact is None:
            logger.warning("Dropped a pick that is not a usable fact: %r", entry)
        elif fact.fact_id not in picks and len(picks) < MAX_PICKS:
            picks[fact.fact_id] = fact
            logger.info("Key fact %s: %s", fact.fact_id, one_line(str(pick.get("why") or ""))[:150])
    return list(picks.values())
