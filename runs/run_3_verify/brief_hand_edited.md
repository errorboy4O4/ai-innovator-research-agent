# Hand-edited version of the run 3 brief

> This brief comes from run 3, whose prompts named this pack's answers (see [`docs/TEST_LOG.md`](../../docs/TEST_LOG.md)), and it was then edited by hand as listed at the end. It is not a clean measure of the pipeline. It is kept because the 12/13 score in the test log graded this version. The unedited output is [`brief.md`](brief.md).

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

## What was edited by hand

1. **Snapshot:** Restored "+18.0% year-on-year" revenue growth figure from source [S3].
2. **Bear case:** Specified "Copper prices rose nearly 14%" to match the literal scope of source [S1] rather than "raw material costs increased by 14%".
3. **Bull case:** Clarified that promoter pledge is "4.1% of promoter holdings" from source [S8].
4. **Bear case:** Reworded the ₹46.3 crore GST demand bullet, labelled the comparison "(our calculation; scale comparison)", and added a bullet with management's stance ("plans to appeal") from source [S7].
5. **Open questions & Sources:** Clarified that S3's figures are internally consistent (its EBITDA and margin agree with its revenue), added the market data disclosure gaps (missing live valuation multiples, full-year cash flow figures, and absolute balance sheet debt/cash figures), and updated the "Used for" cells of S1, S2 and S7 in the Sources table. The model's own sentence said S3's revenue "was independently verified by arithmetic checks against reported margins".
