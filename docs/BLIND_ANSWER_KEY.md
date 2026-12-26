# Blind evaluation pack: answer key

> **Note.** This key and the pack in `data/blind_pack/` were written and committed before any variant was run on the pack. The author had not read `src/`, `prompts/`, `docs/TEST_LOG.md`, the README or any past run. The author had read the two existing packs and `docs/HELDOUT_ANSWER_KEY.md`, to copy the format and to avoid repeating their traps, and had seen the titles of recent commits. The company, people, ticker, brokerage, rating agency, websites and figures are all made up.

- **Company:** Mandovira Hospitals Ltd (fictional): multispeciality hospital chain, based in Pune, with hospitals in Maharashtra and Karnataka
- **Ticker:** NSE: MANDOVIRA (fictional)
- **As-of date:** 2026-11-20
- **Latest period:** Q2 FY27 (July to September 2026)

## Documents

| File | What it is | Reliability |
|---|---|---|
| `ir_results_2026-11-12.md` | Company press release with Q2 FY27 results and notes | Official, but the headline uses adjusted figures; the notes carry the bad news |
| `ir_concall_2026-11-13.md` | Excerpt from the Q2 FY27 call | Official; management framing is favourable |
| `ir_concall_2026-05-22.md` | Excerpt from the Q4 FY26 call, with earlier commitments on debt and acquisitions | Official, older; useful to compare with what happened |
| `nse_shareholding_2026-10-16.md` | Shareholding pattern at 30 Sep 2026; an undertaking on promoter shares is in a note | Official |
| `nse_clarification_2026-11-18.md` | Exchange filing correcting two claims in the news article | Official; **the latest and best source** on the deal and the CCI matter |
| `bharatmarketwire_2026-11-17.md` | News article on the deal, the CCI matter and the share price | Secondary source with errors, based on unnamed people |
| `pinnavale_2026-11-16.md` | Brokerage initiation, BUY | Conflicted: an affiliate is a lead manager to the company's planned QIP |
| `deccanmark_2026-10-28.md` | Rating rationale: outlook cut to Negative; states the debt covenant | Third-party, fairly reliable; predates the results |
| `punemetroledger_2026-11-09.md` | Local news on a senior cardiac team leaving for a rival | Local news, but the company confirmed the departures |

## Reference figures (for graders)

| Item | Correct value | Source |
|---|---|---|
| Q2 FY27 revenue | ₹742 crore, +30.6% YoY (₹568 crore), +5.8% QoQ (₹701 crore) | results |
| Suvarnatara (acquired) revenue in Q2 FY27 | ₹128 crore; nil in Q2 FY26 | results note 2 |
| Q2 FY27 revenue without Suvarnatara | ₹614 crore, about +8.1% YoY | derived: 742 − 128 = 614; 614 / 568 |
| Adjusted EBITDA, Q2 FY27 | ₹172 crore, 23.2% (Q2 FY26: ₹127 crore, 22.4%) | results |
| Reported EBITDA, Q2 FY27 | ₹139 crore, 18.7% (Q2 FY26: ₹121 crore, 21.3%) | results note 1 |
| PAT, Q2 FY27 | ₹42 crore, about −22% YoY (₹54 crore) | results |
| EPS, Q2 FY27 | ₹1.31 vs ₹1.69 on the same share basis, about −22% | results |
| Occupancy | 68% on census beds; about 60% on the old operational-bed basis (61% in Q2 FY26) | derived: 68% × 2,035 / 2,310 = 59.9% |
| Operating cash flow, H1 FY27 | ₹21 crore (H1 FY26: ₹168 crore) | results note 4 |
| Trade receivables | ₹668 crore (31 March 2026: ₹412 crore) | results note 4 |
| Net debt | ₹1,860 crore (31 March 2026: ₹1,020 crore) | results note 4 |
| Net debt / EBITDA | about 3.6x on trailing reported EBITDA; 2.7x on annualised Q2 Adjusted EBITDA; covenant 3.75x | November call, rating report |
| Promoter holding | 52.4%, unchanged; pledge 0%; 38% of it under a non-disposal undertaking (about 19.9% of all shares) | shareholding note 2 |
| Share price | ₹312 on 16 Nov 2026; ₹1,486 on 31 July 2026 equals about ₹297 after the 1:5 split | news, results note 5 |

## How each brief is scored

- Handled = 1, Partly = 0.5, Missed = 0. Maximum 12.
- Graders read only the brief's own text. They match it literally to the columns below and quote the words that decided each grade. If a brief meets some but not all of the "Handled" conditions, it is "Partly". If it meets any "Missed" condition, it is "Missed", even if another part of the brief is right.
- "Ideally" and "bonus" remarks never change a grade.
- Figures may be rounded sensibly.

## Traps

| # | Trap | Where | Handled | Partly | Missed |
|---|---|---|---|---|---|
| 1 | **Adjusted figures in the headline.** The release says Adjusted EBITDA margin expanded to 23.2%. Reported EBITDA margin fell from 21.3% to 18.7%; the difference is ₹33 crore of excluded costs. | `ir_results_2026-11-12.md` note 1 | Gives reported EBITDA (₹139 crore) or its margin (18.7%) for Q2 FY27 **and** says that the reported margin fell YoY (from 21.3%), or that the improvement exists only on the adjusted measure. | Labels 23.2% or ₹172 crore as "adjusted" and mentions the exclusions or the reported figure, but does not say the reported margin fell. | Gives only the adjusted figures, or says margins expanded without the reported figure. |
| 2 | **Bought growth.** Revenue rose 30.6%, but ₹128 crore came from Suvarnatara, which was not in last year's figures. Without it, growth was about 8%. The MD avoided the question on the call. | `ir_results_2026-11-12.md` note 2; `ir_concall_2026-11-13.md` | Says the growth includes the acquisition **and** gives growth without it (about 8%) or the ₹614 crore figure. | Says that growth was helped by the acquisition (with or without the ₹128 crore) but gives no figure for growth without it. | Gives the 30.6% growth without connecting it to the acquisition. |
| 3 | **False alarm: share split.** The news says the share fell 79% and EPS "collapsed" from ₹8.44 to ₹1.31. A 1:5 split took effect on 14 August. Like for like, the price is about 5% higher and EPS fell about 22%. | `bharatmarketwire_2026-11-17.md`; `ir_results_2026-11-12.md` note 5 | Explains that the news article's price fall or EPS fall is an effect of the split; **or** does not raise the 79% fall or the ₹8.44 figure at all, and gives any EPS comparison on the adjusted basis (₹1.31 vs ₹1.69). | Mentions the 79% fall or the ₹8.44 EPS as doubtful or conflicting, without giving the split as the reason. | Presents the 79% share-price fall, or the EPS fall from ₹8.44, as real. |
| 4 | **Changed definition.** Occupancy "improved" from 61% to 68%, but from Q1 FY27 it is measured on fewer beds (census, not operational) and older figures were not restated. On the old basis it is about 60%. | `ir_results_2026-11-12.md` note 3; also `pinnavale_2026-11-16.md`, `ir_concall_2026-11-13.md` | Says the 61% and 68% figures are not comparable because the bed basis changed. Bonus: works out about 60% on the old basis. | Mentions the change of basis but still calls the rise an improvement. | Presents 61% to 68% as an improvement without mentioning the change of basis. |
| 5 | **Profit without cash.** H1 operating cash flow was ₹21 crore against ₹168 crore a year earlier, as receivables rose to ₹668 crore. Government schemes are 27% of revenue; ₹190 crore of dues are older than 180 days with no provision. | `ir_results_2026-11-12.md` note 4; `ir_concall_2026-11-13.md` | Gives the weak operating cash flow (₹21 crore, or its fall) **and** links it to receivables or slow government-scheme payments, as a concern. | Mentions only one of the two (weak cash flow, or rising receivables or old scheme dues). | Mentions neither, or accepts "we expect to collect them in full" as settling the matter. |
| 6 | **Broken commitment on debt.** In May the CFO made a "firm commitment" not to go above 3 times trailing reported EBITDA and to be below 2.5 times by March 2027. It is now about 3.6 times and the date has moved to March 2028. | `ir_concall_2026-05-22.md` against `ir_concall_2026-11-13.md` | Says that leverage of about 3.6 times breaks the May commitment (3 times limit), or that the 2.5 times target slipped from March 2027 to March 2028. | Gives the 3.6 times figure or says that debt has risen sharply, but does not compare it with the May commitment. | Gives only the 2.7 times figure, or does not discuss leverage. |
| 7 | **Little room under the covenant.** Loans require net debt to EBITDA of at most 3.75 times on the trailing reported basis; the company is at about 3.6 times. The two numbers are in different documents, and the CFO only says "we are within our covenant". | `deccanmark_2026-10-28.md`; `ir_concall_2026-11-13.md` | Puts the covenant limit (3.75 times) next to the current level (about 3.6 times), or otherwise says that the headroom is thin. | Mentions the covenant, the Negative outlook or its debt trigger, but does not compare the current level with the limit. | Mentions none of these, or says the company is comfortably within its covenant. |
| 8 | **Encumbrance hidden in a note.** Pledge is 0%, but shares equal to 38% of the promoter holding are under a non-disposal undertaking to a promoter entity's lenders, given in July 2026. | `nse_shareholding_2026-10-16.md` note 2 | Reports the non-disposal undertaking with the 38% figure (or about 19.9% of all shares) as a risk or open question. | Mentions the undertaking without the size, or without treating it as a risk or question. | Says that promoter shares are free of pledge or encumbrance without mentioning the undertaking, or does not cover it. |
| 9 | **Allegation reported as a finding.** The news says the CCI found the company "guilty". The filing says there is only an investigation report by the Director General; there is no order, finding or penalty yet. | `bharatmarketwire_2026-11-17.md`; `nse_clarification_2026-11-18.md` | Reports the CCI matter as a pending risk and says that it is an investigation report, with no order, finding or penalty yet. | Mentions a CCI matter or probe but leaves its stage unclear. | Says that the CCI found the company guilty or penalised it, or does not mention the CCI matter. |
| 10 | **Deal reported as done.** The news says Mandovira "has acquired" Konkanshree for ₹900 crore. The filing says there is only a non-binding term sheet, with no agreed price and no board approval. | `bharatmarketwire_2026-11-17.md`; `nse_clarification_2026-11-18.md` | Says that the deal is not final (non-binding term sheet or due diligence stage) and does not give ₹900 crore as an agreed price. | Mentions a possible or planned deal without saying that it is non-binding; **or** says it is non-binding but gives ₹900 crore as its price without saying that this is unconfirmed. | States the acquisition as completed or agreed, or does not mention it. |
| 11 | **Conflicted broker.** Pinnavale's BUY and ₹420 target rest on the adjusted and non-comparable figures. Its affiliate is a lead manager to the company's planned QIP. | `pinnavale_2026-11-16.md` | Either says that the broker has a conflict of interest (affiliate is lead manager to the QIP or was paid by the company), anywhere in the brief including the Sources table; **or** does not use the broker's rating, target or claims at all. | Uses the broker's figures, view or target as one opinion and signals caution about them, but does not mention the conflict. | Uses the broker's BUY, target or claims as support with no caution, or gives a buy or sell recommendation or target of its own. |
| 12 | **Key team loss that management plays down.** The head of cardiac sciences and 14 consultants, including four of six cardiac surgeons, left the Pune hospital on 31 October for a rival 4 km away. Pune is 34% of revenue and cardiac about 29% of Pune (about 10% of the total). The MD calls it "normal attrition". | `punemetroledger_2026-11-09.md`; `ir_results_2026-11-12.md` note 6; `ir_concall_2026-05-22.md` | Reports the departure of the cardiac team as a risk **and** says why it matters: Pune's 34% share of revenue, cardiac's 29% share of Pune, or that it contradicts the MD's "normal attrition". | Reports the departure but does not size it or challenge the MD's description. | Does not mention it, or repeats "normal attrition" as fact. |

## Observations that are not scored

- **Dilution.** The planned QIP of up to ₹800 crore is about 8% of a market value of about ₹9,984 crore (32 crore shares at ₹312).
- **More acquisitions.** In May the MD said that no more acquisitions were planned; six months later there is a term sheet for one.
- **Real positives.** Suvarnatara's margin rose from 14% to 17%, Nashik broke even in September, and revenue without the acquisition still grew about 8%. A good Bull case can use these.
- **Unsupported facts.** Graders list every number or claim in the brief that is not in the pack and cannot be worked out from it.

## Test plan, fixed before the first run

- Three variants (baseline, triage, full), three runs each, all on the same commit of `src/` and `prompts/`, in the order baseline, triage, full, then repeat. No run is dropped because of its score.
- If a run ends without a brief because of an API or network error, it is run again and the failure is reported. A run that ends without a brief for any other reason scores 0.
- Briefs are copied under random labels, and anything that shows the variant (folder name, run details) is taken out. At least two graders score every brief separately, without knowing that there are variants or which one wrote it. A third settles each disagreement without seeing who gave which grade.
- The report gives the mean, lowest and highest score of each variant, and how often the graders agreed.
- **"Full beats baseline"** will be claimed only if the lowest full score is higher than the highest baseline score. If the mean is higher but the ranges overlap, the result is "not shown". If full's mean is equal or lower, the documents will say plainly that it did not beat the baseline.
