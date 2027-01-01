"""Extract facts from a made-up pack and count the terms found. The list of terms was
written before any run. Usage: count.py <repo with src and prompts> <pack> <runs> <out.json>"""

import json
import re
import sys
from datetime import date
from pathlib import Path

repo, pack, runs, out = sys.argv[1:5]
sys.path.insert(0, repo + "/src")
from dotenv import load_dotenv  # noqa: E402

load_dotenv("D:/ai-innovator-research-agent/.env")
from research_agent import extract  # noqa: E402
from research_agent.ingest import load_research_pack  # noqa: E402
from research_agent.models import TriageResult  # noqa: E402
from research_agent.sanitize import sanitise_all  # noqa: E402

A = {
    "lease end": r"hosur.*(30 june 2026|june 2026)",
    "no renewal": r"(no right to renew|not.*renew|no.*renewal|cannot.*renew)",
    "landlord's plan": r"(housing|develop)",
    "tax refund ends": r"(refund|tax).*(31 march 2025|march 2025)",
    "contract ends": r"30 november 2024",
    "no new terms": r"(no terms|not (been )?agreed|no.*agreed)",
    "rival bids": r"(two other|bids)",
    "guarantee condition": r"(profitable|two years in a row|falls away)",
    "cover excludes lost orders": r"(orders lost|lost orders|pays nothing|does not (cover|pay))",
    "restart depends on approval": r"(fire department|approval)",
    "application not filed": r"(not (yet )?(been )?filed|application)",
    "fund may sell from": r"15 september 2024",
    "right to directors": r"two directors",
}
B = {
    "hospital agreement ends": r"indore.*31 august 2025|31 august 2025.*indore",
    "assets pass free": r"(free of charge|pass.*hospital)",
    "fresh tender": r"(tender|first refusal)",
    "duty relief ends": r"30 september 2024",
    "rate after": r"18 ?%",
    "licence ends": r"31 december 2025",
    "renewal condition": r"(only if|extend).*200",
    "loan condition": r"pledge",
    "pledge not created": r"not (yet )?(been )?created|no pledge",
    "warranty excludes": r"(exclud|not cover).*tube|tube.*(exclud|not cover)",
    "trust's share of profit": r"trust.*2 crore|2 crore.*trust|non.controlling",
    "no-compete ends": r"30 june 2025",
    "no successor": r"no successor|not.*(named|replaced)|successor",
}
keys = {"pack_a": A, "pack_b": B}[pack]
docs, _ = sanitise_all(load_research_pack(Path(__file__).parent / pack, date(2024, 8, 31)))
result = []
for run in range(int(runs)):
    dropped, facts = 0, []
    for d in docs:
        t = TriageResult(
            doc_id=d.id,
            entity_match=True,
            entity_note="",
            source_class="official_filing",
            reliability="high",
            usable="full",
            reason="",
            published=d.published,
        )
        fs, dr = extract.extract_facts(d, t)
        dropped += dr
        facts += fs
    texts = [
        f"{f.entity} {f.metric} {f.value} {f.statement}".lower().replace("_", " ") for f in facts
    ]
    found = [k for k, p in keys.items() if any(re.search(p, x) for x in texts)]
    numbers = sum(bool(re.search(r"\d", f.value)) for f in facts)
    print(
        pack,
        run + 1,
        f"terms {len(found)}/{len(keys)}",
        "facts",
        len(facts),
        "with figures",
        numbers,
        "dropped",
        dropped,
        "| missing:",
        ", ".join(k for k in keys if k not in found),
        flush=True,
    )
    result.append({"found": found, "facts": [f.model_dump(mode="json") for f in facts]})
Path(out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
