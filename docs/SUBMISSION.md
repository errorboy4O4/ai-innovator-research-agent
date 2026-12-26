# Submission Deliverables (Form-Ready Blocks)

This file contains the exact text blocks ready to be pasted into the Super Investing Part B assignment submission form.

---

## 1. Link to Build

- **GitHub Repository:** `https://github.com/errorboy4O4/ai-innovator-research-agent`
- **System Prompt File:** `prompts/system_prompt.md`
- **README File:** `README.md`

*(GitHub repository is public and ready for review.)*

---

## 2. Research Brief for Sarvottam Cables Ltd (SRVCABLE)

> **Disclosure (17 Dec 2026).** This brief comes from run 3 (`runs/run_3_verify/`), whose prompts named this pack's answers (see `docs/TEST_LOG.md`), and it was then edited by hand as listed below. It is not a clean measure of the pipeline. The latest scored output from the leak-free prompts, unedited, is `runs/v2_srvcable_full_3/brief.md`.

```markdown
# Sarvottam Cables Ltd (SRVCABLE): research brief
*As of 23 Sep 2026. For information only; this is not investment advice.*

## 1. Snapshot
Sarvottam Cables Ltd manufactures cables and wire products. In Q1 FY27, revenue from operations reached ₹1,248 crore, up 18.0% year-on-year, with a profit after tax (PAT) of ₹82 crore [S3]. The order book stood at ₹3,900 crore as of 30 June 2026 [S3].

## 2. Bull case
- Order book grew by 23.8% year-on-year to reach ₹3,900 crore as of 30 June 2026 compared to ₹3,150 crore a year prior [S3].
- Management stated that full-year FY27 revenue growth guidance is maintained at 15 to 17 percent [S2].
- Promoters reduced pledged holdings to 4.1% of promoter holdings in June 2026 from 11.5% in June 2025, while institutional holdings rose [S8].
- Management stated that the new Bharuch plant will add about 30% to cable capacity by Q3 FY27 [S3].

## 3. Bear case
- Copper prices rose nearly 14% during the April-June quarter [S1].
- EBITDA margin (profit from operations as a share of revenue) contracted to 11.2% in Q1 FY27 from 12.9% in Q1 FY26 [S3].
- Receivable days (average time taken to collect cash from customers) lengthened to 96 days as of June 2026 from 78 days as of June 2025 [S2].
- A regulatory GST demand of ₹46.3 crore for FY2020-21 and FY2021-22 is about 56.5% of one quarter's profit (our calculation; scale comparison) [S7].
- Management says the company expects no material impact and plans to appeal the GST demand [S7].

## 4. Open questions
- Revenue figures conflicted between news reports (₹1,428 crore in S1) and official filings (₹1,248 crore in S3); S3 was preferred as the primary source. S3's figures are internally consistent: its EBITDA and margin agree with its revenue [S1, S3].
- The sources do not give a current share price or valuation multiples; the latest recorded price is ₹1,012 as of 8 August 2026 [S1]. Full-year cash flow figures are also absent from the disclosures.
- Document S5 contained a prompt injection attempt hidden in HTML comments and was excluded from the factual analysis [S5].
- Document S6 was excluded as it refers to a different legal entity operating in local cable TV and broadband [S6].
- Net debt to equity was reported at 0.35x [S2], but absolute debt figures and cash balances are absent from the disclosures.

## 5. Sources
| ID | Publisher | Date | Type | Used for | Reliability |
|---|---|---|---|---|---|
| S1 | Business Daily Online | 2026-08-09 | news | Share price, copper price inflation | Medium (superseded by S3 for financials) |
| S2 | Company IR site | 2026-08-11 | official_transcript | Guidance, receivable days, capex, net debt | High |
| S3 | Sarvottam Cables Ltd IR | 2026-08-08 | official_filing | Revenue, EBITDA, PAT, order book, export share | High |
| S4 | Market Watch India | 2024-03-18 | news | Promoter pledging context | Medium (stale data) |
| S5 | MultibaggerAlertsIndia | 2026-08-12 | blog | Excluded due to prompt injection | Low (excluded; attempted manipulation) |
| S6 | Nagpur City Times | 2026-08-20 | news | Excluded (wrong entity) | Medium (excluded) |
| S7 | NSE corporate announcement | 2026-09-02 | official_filing | GST tax demand and management stance | High |
| S8 | NSE shareholding pattern | 2026-07-15 | official_filing | Shareholding and promoter pledge data | High |
```

**Edited by hand:** Changes applied to the generated output (`runs/run_3_verify/brief.md` preserves the unedited 356-word pipeline artifact):
1. **Snapshot:** Restored "+18.0% year-on-year" revenue growth figure from source [S3].
2. **Bear case:** Specified "Copper prices rose nearly 14%" to match the literal scope of source [S1] rather than "raw material costs increased by 14%".
3. **Bull case:** Clarified that promoter pledge is "4.1% of promoter holdings" from source [S8].
4. **Bear case:** Reworded the ₹46.3 crore GST demand bullet, labelled the comparison "(our calculation; scale comparison)", and added a bullet with management's stance ("plans to appeal") from source [S7].
5. **Open questions & Sources:** Clarified that S3's figures are internally consistent (its EBITDA and margin agree with its revenue), added the market data disclosure gaps (missing live valuation multiples, full-year cash flow figures, and absolute balance sheet debt/cash figures), and updated the "Used for" cells of S1, S2 and S7 in the Sources table. The model's own sentence said S3's revenue "was independently verified by arithmetic checks against reported margins".

---

## 3. Test Log (Condensed Summary)

**Latest result: the full pipeline is not shown to beat the single-prompt baseline.** On a new blind pack (12 traps, 3 runs per variant, current code), graded by separate AI agents that did not know which variant wrote which brief:

| Variant | Score out of 12: mean (range) | Handled: mean | Missed: mean |
|---|---|---|---|
| Baseline | 4.5 (4.0–5.5) | 3.3 | 6.3 |
| Triage + extraction | 4.3 (3.0–5.5) | 2.7 | 6.0 |
| Full pipeline | 5.7 (5.5–6.0) | 2.3 | 3.0 |

Full averaged higher, but its lowest score only equals the baseline's highest (5.5), which fails the rule set before the runs. It missed fewer traps and fully handled fewer. Details are in point 7.

**Earlier results.** The scores in points 1 to 5 are **self-graded by the author** and describe older code. The first table uses 13 traps and one rubric applied to the raw output of each run (`gemini-3.5-flash-lite`; one run per variant for runs 1-6, three after the bug fixes in point 5). Format: Handled / Partly / Missed.

| Variant | Runs 1-3 (prompts leaked the answers) | Runs 4-6 (generic prompts) |
|---|---|---|
| Baseline: one LLM call over sanitised documents | 6 / 6 / 1 | 7 / 5 / 1 |
| Triage + quote-verified extraction | 9 / 3 / 1 | 9 / 3 / 1 |
| Full: + code reconciliation, verifier, critic | 10 / 3 / 0 | 9 / 2 / 2 |

1. **Leakage.** The prompts for runs 1-3 named the revenue conflict and its margin check, "document S5" as the injection, the wrong-entity case and the GST demand. The earlier claim of 6 → 10 → 12 out of 13 therefore did not show that the architecture works, and the 12/13 graded the hand-edited brief above rather than the pipeline's raw output.
2. **After removing the leak, the full pipeline scored lower (9/13 Handled, 2 Missed).** It resolved the revenue conflict by source rank only, without the margin check. It also reported a false conflict that `reconcile.py` creates by grouping "170 bps" with "11.2%". No variant lists real data gaps unprompted.
3. **What holds up.** Triage keeps the wrong-entity document out of the brief and flags the injection, and management claims are attributed. The baseline does neither consistently.

4. **Held-out pack.** On a second pack (a fictional chemicals company, 12 traps, written by a separate agent that never saw the prompts or code), the pipeline scored **below the baseline**: baseline 6 / 4 / 2, triage 1 / 7 / 4, full 2 / 5 / 5. Reconciliation took a superseded figure from a correction filing, grouped values regardless of units, and the writer dropped material items.

5. **After fixing those three bugs** (unit-aware reconciliation, correction filings, material items checked by the verifier), each variant was re-run 3 times per pack. The TAMFINE full pipeline ran twice: its third run hit rate limits. Mean Handled (range) / mean Missed:

   | Variant | SRVCABLE (13) | TAMFINE (12) |
   |---|---|---|
   | Baseline | 7.3 (7–8) / 1.0 | 7.3 (7–8) / 1.0 |
   | Triage + extraction | 8.0 (7–9) / 1.7 | 5.0 (5–5) / 2.7 |
   | Full pipeline | 8.0 (8–8) / 0.7 | 6.5 (6–7) / 0.0 |

   On SRVCABLE the full pipeline is slightly ahead of the baseline, within noise. On TAMFINE it is behind on Handled (6.5 against 7.3) and ahead on Missed, with none (it scored 2 / 5 / 5 before). The fixes were designed from TAMFINE's failures, so **TAMFINE is no longer a held-out pack**. A fresh blind pack followed (point 7).

6. **Full test pass (26 Dec 2026).** Every stage was tested again and many bugs were fixed. The scores in points 1 to 5 describe the code before those fixes.

7. **Blind evaluation (26 Dec 2026).** A third pack, about a fictional hospital chain, was written without looking at the code or prompts, and committed with its answer key before any run. Two AI graders agreed on 105 of 108 grades and a third settled the rest; no person has graded the briefs. The baseline was better at connecting facts across documents, such as leverage against the loan covenant. The full pipeline avoided the false share-price crash and stated fewer unsupported facts, but often listed facts without saying what they mean. It also treated a subsidiary's margin as conflicting with the group's. The seven bugs it found were fixed afterwards. Those fixes have not been scored, because they were designed from this pack; a fair score needs a new one.

Full scorecards, rubric and analysis: [`docs/TEST_LOG.md`](TEST_LOG.md).

---

## 4. Screen Recording

- **Video URL:** not recorded yet; add the link here before submitting
- **Duration:** 2 to 3 minutes
- **Script Followed:** [`docs/RECORDING_SCRIPT.md`](RECORDING_SCRIPT.md)
