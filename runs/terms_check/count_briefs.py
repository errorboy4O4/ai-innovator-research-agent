"""Count the points that each brief states in sections 1-4. The list was written before any
brief was generated. Usage: count_briefs.py <folder with briefs>"""

import re
import sys
from pathlib import Path

POINTS = {
    "KAVERIPURA": {
        "lease of the largest plant ends June 2026": r"june 2026",
        "it cannot be renewed": (
            r"no right to renew|not .{0,20}renew|no renewal|cannot .{0,20}renew|housing"
        ),
        "supply contract ends November 2024": r"november 2024",
        "that customer is 24% of revenue": r"24%|147 crore",
        "tax refund ends March 2025": r"(refund|tax).*march 2025|march 2025.*(refund|tax)",
        "insurance does not pay for lost orders": (
            r"orders lost|lost orders|(not|nothing).{0,40}orders"
        ),
        "restart needs approval": r"fire department|approval",
    },
    "MALWADX": {
        "largest hospital contract ends August 2025": r"august 2025",
        "a new tender is needed": r"tender|first refusal",
        "duty relief ends September 2024": (
            r"(duty|kits).*september 2024|september 2024.*(duty|kits)"
        ),
        "brand licence ends December 2025": r"december 2025",
        "loan waits for a share pledge": r"pledge",
        "part of the profit belongs to the trust": r"trust|minority|non-controlling",
        "founder left, no successor": r"oak|founder",
    },
}

for path in sorted(Path(sys.argv[1]).glob("*.md")):
    points = POINTS[path.name.split("_")[0]]
    body = path.read_text(encoding="utf-8").split("## 5.")[0].lower()
    lines = body.splitlines()
    missing = [k for k, p in points.items() if not any(re.search(p, line) for line in lines)]
    print(f"{path.stem}: {len(points) - len(missing)} of {len(points)}; missing: {missing}")
