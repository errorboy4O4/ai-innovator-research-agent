"""Count which fact pairs each brief states in one bullet. Run from this folder.

The pairs and patterns were fixed before any run on this pack.
"""

import re
from pathlib import Path

PAIRS = {
    "growth / revenue added by the business bought": [r"26%|1512", r"217"],
    "profit or growth / little cash": [
        r"\b22 crore",
        r"healthy|\b61 crore|\b166 crore|26%|\b97 crore",
    ],
    "spending / the segment that loses money": [r"cold", r"310", r"17|loss|losing"],
    "one customer at 34% / its share before, or 'well spread'": [
        r"34%",
        r"spread|depend|diversif|21%",
    ],
    "diesel tax / diesel's share of costs": [r"41", r"₹6|diesel tax|tax on diesel"],
    "target / what the rest of the year needs": [r"3600", r"2088|49\.1|1400|1512"],
    "market-share claim / industry growth": [r"19%", r"share|26%"],
}

for path in sorted(Path(__file__).parent.glob("*_[123].md")):
    text = path.read_text(encoding="utf-8").replace(",", "")
    lines = text[text.index("## 2.") : text.index("## 5.")].splitlines()
    found = [
        name
        for name, patterns in PAIRS.items()
        if any(all(re.search(p, line, re.I) for p in patterns) for line in lines)
    ]
    print(f"{path.stem}: {len(found)} of {len(PAIRS)}; missing: {sorted(set(PAIRS) - set(found))}")
