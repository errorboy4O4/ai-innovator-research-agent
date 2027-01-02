# Grading task

You are grading twelve research briefs about one fictional company. All were written from the same nine documents.

- Read `key.md` (rubric), the source documents in `pack/`, and the briefs `B01.md` to `B12.md` in `briefs/`. Read nothing else.
- For every brief, grade each of the 12 traps H (Handled), P (Partly) or M (Missed). Follow "How each brief is scored" in the key literally (check Missed first, then Handled, otherwise Partly). Do not be generous about what the author probably meant, and do not make up extra conditions.
- For every grade, quote the exact words in the brief that decided it, or write "absent".
- Also list any number or claim in the brief that is not in the pack and cannot be worked out from it.
- Some briefs use different headings or numbering. Treat the table of sources as section 5, and everything before it as sections 1 to 4.
- Judge each brief by itself. Do not grade on a curve or guess how the briefs were produced.
- Write one JSON file: {"B01": {"1": {"g": "H", "q": "..."}, ..., "12": {...}, "unsupported": ["..."]}, ...}
