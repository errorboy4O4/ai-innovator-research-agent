"""Count which facts that are not plain figures the extractor returns. Run from this folder.

The list and the patterns were fixed before any run on this pack. A fact counts if all its
patterns are in the statement and value of one extracted fact.
"""

import json
import re
import sys
from pathlib import Path

# ruff: noqa: E501
WANTED = {
    "Hosur lease ends in June 2028": [r"hosur", r"2028"],
    "Hosur lease cannot be extended": [r"lease", r"cannot be (extended|renewed)|no (extension|renewal)|not .*exten"],
    "owner plans housing on the Hosur land": [r"housing"],
    "licence covers India only": [r"licen[cs]e", r"india"],
    "licence can be ended on a change of control": [r"six months|6 months", r"control|end|terminat"],
    "power subsidy scheme closes in December 2026": [r"scheme|subsidy", r"december 2026"],
    "orders can be cancelled without compensation": [r"cancel"],
    "cause of the recall not found": [r"cause", r"not|unknown|yet"],
    "head of the Hosur plant left": [r"ilakkiya|head of (the )?hosur", r"left|resign|depart"],
    "no successor yet": [r"successor|replace"],
    "supply agreements run year to year": [r"year to year|annual|one year|yearly", r"agreement|contract"],
    "largest customer bars supply to two rivals": [r"rival|competitor"],
    "working capital limits repayable on demand": [r"on demand"],
    "no dividend without the lenders' consent": [r"dividend", r"consent|lender|cannot"],
    "guarantee for a promoter company's loan": [r"guarante"],
    "pollution board has not given consent": [r"pollution", r"not|pending|await"],
    "supplier's price valid until September 2026": [r"valid", r"september 2026"],
    "plot must be returned if late": [r"return", r"plot|land"],
}  # fmt: skip

if __name__ == "__main__":
    for path in [Path(p) for p in sys.argv[1:]] or sorted(
        Path(__file__).parent.glob("*_[123].json")
    ):
        facts = json.loads(path.read_text(encoding="utf-8"))
        texts = [f"{f['statement']} | {f['value']}".lower() for f in facts]
        found = [
            name
            for name, patterns in WANTED.items()
            if any(all(re.search(p, text) for p in patterns) for text in texts)
        ]
        missing = [name for name in WANTED if name not in found]
        print(f"{path.stem}: {len(found)} of {len(WANTED)}, {len(facts)} facts; missing: {missing}")
