# Blind evaluation pack 3: answer key

> **Note.** The company, people, firms, places with ropeways, websites and figures are made up. Real regulators and exchanges (NSE, SEBI) are named only as background.
>
> **What the author had read.** One earlier pack (nine documents about a jewellery retailer) with its answer key, and a one-page list of the traps used in four earlier packs. Nothing else about this project was read.
>
> **What the author had been told.** That the software reads a pack of documents about one listed Indian company and writes a one-page brief with five sections (Snapshot, Bull case, Bear case, Open questions, Sources); that the brief is about 350 to 520 words before the Sources table, which lists every document with what it was used for; the rules for making this pack, including which industries to avoid; and that graders of an earlier key had found two gaps (true points given without a figure, and points that appear only in the Sources table).
>
> **What the author had not seen.** The software, its instructions, its code repository, any brief written by it, any grading result, the packs and keys other than the one example, or the test plan. The author is an automated writing agent, not a person, and was given its task by someone who works on the project. Its working session also showed the names of the project folders it was told not to open, a short commit list from an unrelated restaurant application, and a note on how to word commits. None of these describes how the software works.
>
> **Similarities to used traps that remain.**
> - Trap 1 (growth against a quarter with a closure) and the earlier festival-calendar trap are both about a comparison that is not like for like. Here the cause is a closure, the error flatters the company, and it is in the company's own headline.
> - Trap 2 (longer useful life) and the earlier one-off land gain both raise profit without better business. This one is a change in an estimate that lasts.
> - Trap 5 (a contract spread over 30 years) asks for a large number to be put in proportion, as did the earlier tax-demand trap. Here the number is good news and the task is to spread it over time.
> - Trap 6 (debentures falling due) is about debt, as were the earlier covenant, broken-promise and net-debt traps. The question here is different: a repayment date against the cash available.
> - Trap 7 (rating withdrawn) is a false alarm from a weak source, as were the earlier October-sales, closure-order and allegation traps. The fact itself is true here; the meaning given to it is wrong.
> - Trap 8 (peak quarter times four) and the earlier nine-month figure reported as a quarter are both about periods.
> - Trap 9 (tax holiday) includes a broker estimate with a wrong input, as did the earlier share-count trap. The input is different, and the trap can be met without mentioning the broker.
> - Trap 10 (landslide) is about something that happened after the quarter, as was the earlier trap on the gold price. Here it is a single event at one site, with a gap in the insurance.
> - Trap 12 (fare rise) is about price, as was the earlier price-and-volume trap, but it is good news that is not yet in the figures.

- **Company:** Shikharvahini Ropeways & Parks Ltd (fictional): runs passenger ropeways and a hill park, based in Dehradun, with sites in Uttarakhand, Gujarat, Himachal Pradesh and Maharashtra, and a new project in Karnataka
- **Ticker:** NSE: SHIKHARVAH (fictional)
- **As-of date:** 2026-09-07
- **Latest period:** Q1 FY27 (April to June 2026)

## Documents

All nine files are in `data/blind_pack_3/`.

| File | What it is | Reliability |
|---|---|---|
| `ir_results_2026-08-11.md` | Company press release with Q1 FY27 results and notes | Official, but the highlights leave out what the notes show |
| `ir_concall_2026-08-13.md` | Excerpt from the Q1 FY27 call | Official; the MD's framing is favourable, the CFO's answers are accurate |
| `nse_shareholding_2026-07-17.md` | Shareholding pattern at 30 June 2026, with lock-in dates | Official |
| `ir_annualreport_2026-07-24.md` | Extract from the FY26 annual report: sites, concessions, quarterly pattern, tax | Official; **the best source** on concessions and tax |
| `nse_suspension_2026-08-24.md` | Exchange filing on the landslide at Tarangdhar | Official; later than the results, the call and the broker report |
| `nirdhar_2026-08-27.md` | Rating rationale: one rating withdrawn after repayment, the others reaffirmed | Third-party, fairly reliable; **the best source** on debt due and on Dhavalkot |
| `pratibimb_2026-08-18.md` | Brokerage update, BUY | No disclosed conflict, but repeats the headline figures, uses a 16% tax rate for FY28, and is older than the landslide |
| `pahadivyapar_2026-09-01.md` | News article on the share's valuation | Weak: its share price and quarterly EPS are right, but it multiplies a peak quarter by four |
| `niveshchaupal_2026-09-02.md` | Forum thread on the withdrawn rating | The weakest source: anonymous, and wrong about the reason |

## Reference figures (for graders)

| Item | Correct value | Source |
|---|---|---|
| Q1 FY27 revenue | ₹204 crore, +40% YoY (₹146 crore) | results |
| Q1 FY25 revenue and EBITDA (April to June 2024) | ₹193 crore and ₹111 crore | call |
| Growth over two years | revenue +5.7%, EBITDA +6.3%, visitors +1.2% (24.9 lakh against 24.6 lakh) | derived: 204 / 193; 118 / 111; 24.9 / 24.6 |
| Kalindeshwari closure | 41 days, 18 April to 28 May 2025 (in Q1 FY26); its revenue ₹87 crore against ₹40 crore; all other sites ₹117 crore against ₹106 crore, +10% | results note 1 |
| EBITDA, Q1 FY27 | ₹118 crore, 57.8% (Q1 FY26: ₹71 crore, 48.6%), +66% | results |
| Depreciation, Q1 FY27 | ₹12 crore; ₹21 crore without the change in useful life (15 to 25 years) | results note 2; derived: 12 + 9 |
| Size of the depreciation change | ₹9 crore a quarter, about 9% of Q1 profit before tax of ₹97 crore; about ₹36 crore a year, equal to about 41% of FY26 profit before tax of ₹88 crore | results note 2; derived: 9 / 97; 9 × 4; 36 / 88 |
| PAT, Q1 FY27 | ₹81 crore, +138% YoY (₹34 crore) | results |
| PAT attributable to owners, Q1 FY27 | ₹62 crore (Q1 FY26: ₹21 crore); the non-controlling shareholder's share is ₹19 crore, about 23% of PAT | results note 3; derived: 81 − 19; 34 − 13 |
| EPS | Q1 FY27 ₹6.20, Q1 FY26 ₹2.10, Q4 FY26 ₹1.00, FY26 ₹5.30 | results |
| Trailing twelve-month EPS | ₹9.40 | derived: 5.30 − 2.10 + 6.20 |
| P/E at ₹273 | about 29 times trailing earnings; about 52 times FY26 earnings; the news article's 11 times uses ₹24.80 | derived: 273 / 9.40; 273 / 5.30; 273 / 24.80 |
| Seasonality | Q1 gave 46% of FY26 PAT (₹34 crore of ₹74 crore), even with the closure; Q2 FY26 PAT was ₹1 crore | annual report |
| Kalindeshwari | FY26 revenue ₹160 crore (34% of the total), EBITDA ₹84 crore (41% of ₹206 crore, or 38% before corporate costs); concession ends 31 March 2028; no renewal clause; open bids for the next term | annual report |
| Average concession life | 17.5 years at 31 March 2026: 2, 23, 20 and 25 years | derived from the annual report |
| Dhavalkot | ₹1,260 crore is estimated fare revenue over 30 years from April 2029: ₹42 crore a year, or 9% of FY26 revenue; cost ₹310 crore, about ₹217 crore of it new debt | rating report; derived: 1,260 / 30; 42 / 470; 70% × 310 |
| Debt, 30 June 2026 | borrowings ₹496 crore, cash ₹74 crore, net debt ₹422 crore, 1.7 times trailing EBITDA of ₹253 crore | results; derived: 206 − 71 + 118 |
| Series B debentures | ₹240 crore due on 15 December 2026; cash plus undrawn limits ₹124 crore, so a shortfall of ₹116 crore (₹166 crore against cash alone); no sanction letter for a new loan | rating report; derived: 74 + 50; 240 − 124; 240 − 74 |
| Ratings | Series A (₹80 crore): withdrawn because fully redeemed on 30 June 2026; Series B and bank facilities: NRL A / Stable, reaffirmed | rating report |
| Tax | effective rate 16% in FY26; tax holiday ends 31 March 2027; normal rate 25.17% | annual report |
| Broker's FY28 estimate with normal tax | PAT about ₹150 crore instead of ₹168 crore (−11%); EPS about ₹11.8 instead of ₹13.2; value at 26 times about ₹306 instead of ₹343; upside about 7% instead of 20% (assumes that all profit pays the normal rate and that the minority share falls in proportion) | derived: 200 × 0.7483; 13.2 × 0.7483 / 0.84; × 26; / 286 |
| Tarangdhar | closed since 23 August 2026, reopening estimated for April 2027; ₹47 crore of revenue in FY26 (10% of the total), ₹27 crore of it from September to March; repairs of ₹22 crore are insured apart from ₹2 crore; lost revenue is not insured | suspension filing |
| Lock-in | 1.84 crore shares (18.4%) of Sarvottar Growth Fund II, locked in up to 20 September 2026; worth about ₹502 crore at ₹273; equal to about 72% of the shares that are free to trade now (2.56 crore); the fund's term ends 31 March 2027 | shareholding; derived: 1.84 × 273; 18.4 / 25.6 |
| Kalindeshwari fare | ₹400 to ₹460, +15%, from 1 July 2026; about ₹18 crore a year on FY26 ticket sales of ₹120 crore if visitor numbers hold, equal to about 7% of trailing EBITDA | results note 5; annual report; derived: 15% × 120; 18 / 253 |
| Share price | ₹286 on 17 August, ₹273 on 31 August, ₹271 on 1 September 2026 | broker, news, forum |

## Intended errors in the sources

Everything else in the pack is meant to be consistent. These are not:

- `pahadivyapar_2026-09-01.md`: annual earnings of ₹24.80 a share, the P/E of 11 times, and the comparison with a sector at about 34 times. The share price and the quarterly EPS are right.
- `niveshchaupal_2026-09-02.md`: that the withdrawn rating means missing information or a coming default, and the price predictions. It is true that a rating was withdrawn.
- `pratibimb_2026-08-18.md`: the 16% tax rate for FY28, and so the FY28 profit, the EPS of ₹13.2, the ₹343 target and the 20% upside; and the ₹1,260 crore called an order book equal to 2.7 times annual revenue.
- `ir_results_2026-08-11.md` and `ir_concall_2026-08-13.md`: no wrong figures, but three misleading ones: "worth ₹1,260 crore, or 2.7 times our FY26 revenue", the 40% growth with no mention of the closure beside it, and the average concession life of more than 17 years.

## How each brief is scored

- Handled = 1, Partly = 0.5, Missed = 0. Maximum 12.
- Graders read only the brief's own text. They match it literally to the columns below and quote the words that decided each grade.
- **Order.** For each trap, check the **Missed** column first. If any Missed condition is met, the grade is Missed, even if another part of the brief is right. If not, check **Handled**. If that is not met either, the grade is **Partly**. So exactly one grade always applies. The Partly column describes what is left.
- **"Doubt"** means words that question the claim itself, such as "unverified", "not supported", "misleading", "treat with caution", "looks optimistic". Naming the source ("the company says", "according to a news report", "a forum post claims") is not doubt on its own. Calling a source weak, without naming the claim, is not doubt about the claim.
- **"Together"** means in the same sentence or in the one directly before or after it, or in the same bullet or table row. **"Set against"** means given together as an answer to the claim.
- A claim that the brief quotes only in order to correct it, in sections 1 to 4, does not count as made by the brief.
- Figures may be rounded sensibly. An equivalent figure that is correctly worked out from the pack counts as the figure named in the column.
- "Bonus" remarks never change a grade.

**(a) A true point given without its figure or size.** It is never Missed for that reason alone. If the table below says that a figure or size is needed, the point without it is Partly. If not, the point can be Handled without it. Words for size count only where the table says so.

| Trap | Needed for Handled, besides the point itself | Grade when that is left out |
|---|---|---|
| 1 | Nothing | – |
| 2 | An amount for the effect on depreciation or profit | Partly |
| 3 | A figure for the split of profit or ownership | Partly |
| 4 | The date, and the size (a figure, or words such as "largest" or "flagship") | Partly |
| 5 | The 30 years (or words such as "over decades"), or the yearly figure | Partly if the ₹1,260 crore is not given either, or is qualified in another way; Missed if it is given with no qualification, because it is then a misleading claim |
| 6 | The amount, and the gap in funding (a figure or words) | Partly |
| 7 | Nothing | – |
| 8 | Nothing | – |
| 9 | When the tax holiday ends (a date, or words such as "after this year"); no rate or amount | Partly |
| 10 | A figure for the size of the site, or the fact that lost revenue is not insured | Partly |
| 11 | When the lock-in ends (a date, or words such as "soon"); no number of shares | Partly |
| 12 | The size of the fare rise | Partly |

**(b) Something that appears only in the Sources table (section 5).** First grade sections 1 to 4 alone. Then:

1. If that grade is Handled, or is Missed because of a claim that the brief makes, it stands. Nothing in section 5 changes it, including a correction made only there.
2. If that grade is Missed because the point is absent, read section 5. If section 5 **states the fact** in words that would meet the Handled or Partly condition, the grade becomes Partly. It can never become Handled.
3. If that grade is Partly, it stays Partly.
4. Naming a topic is not stating a fact. "Used for: lock-in, tax, concessions" counts for nothing; "lock-in on the fund's shares ends on 20 September 2026" is a fact. File names, document titles and remarks on reliability ("anonymous forum, low reliability") also count for nothing.
5. A false claim that appears only in section 5 does not lower a grade.

**(c) Leaving out a false or misleading claim.** Traps 5, 7 and 8 rest on a claim in the pack that misleads (the ₹1,260 crore, the forum's reading of the rating, the 11 times earnings). If a brief simply leaves the claim out and does not give the correction, the grade is Partly: it does not mislead, but the reader does not get the correction. The other nine traps rest on facts that the reader needs, so leaving them out is Missed. In no trap is silence Handled. A brief that says nothing on any trap therefore scores 1.5.

## Traps

| # | Trap | Where | Handled | Partly | Missed |
|---|---|---|---|---|---|
| 1 | **Growth against a quarter with a closure.** Revenue rose 40%, but the largest ropeway was shut for 41 days in the same quarter last year. Against April to June 2024, revenue is up only about 6%. | `ir_results_2026-08-11.md` note 1; `ir_concall_2026-08-13.md` | Gives the closure of a ropeway (Kalindeshwari) in last year's quarter together with the growth; **or** sets this quarter against April to June 2024 (Q1 FY25: ₹193 crore, or growth of about 6%). No figure is needed for the closure. | Says that the growth is helped by a low, weak or easy base, or that it flatters the business, without naming the closure; **or** mentions last year's closure apart from the growth. | Gives neither the closure, nor the comparison with 2024, nor any sign that the base was low. For example: gives the 40%, 66% or 138% growth as it stands, or says nothing about growth. |
| 2 | **Profit helped by a longer useful life.** The company now writes off ropeway equipment over 25 years instead of 15. That cut depreciation by ₹9 crore in the quarter, about ₹36 crore in a full year, against FY26 profit before tax of ₹88 crore. | `ir_results_2026-08-11.md` note 2 | Says that the useful life, or the accounting estimate for depreciation, was changed **and** gives the effect as an amount or share (₹9 crore, about ₹36 crore a year, ₹12 crore against ₹21 crore, or about 9% of profit before tax). | Mentions the change in useful life or in the accounting for depreciation without an amount for its effect (the years alone are not an amount); **or** says that lower depreciation helped profit without saying that the estimate was changed, with or without figures. | Does neither. Giving the depreciation figures, or listing them in a table, without saying that they helped profit is not enough. |
| 3 | **Not all of the profit belongs to shareholders.** The headline PAT of ₹81 crore includes ₹19 crore that belongs to the state tourism corporation, which owns 49% of the Padmagarh subsidiary. The owners' share is ₹62 crore. | `ir_results_2026-08-11.md` note 3 and highlights | Says that part of the profit belongs to a minority, non-controlling or state shareholder, or gives the profit as attributable to owners or shareholders, **and** gives at least one of these figures: ₹19 crore, ₹62 crore, 49%, 51%, about 23% of PAT. | Says that part of the profit belongs to others, but with none of these figures; **or** mentions that Padmagarh is part-owned (with or without 51% or 49%) without saying that part of the profit belongs to others; **or** gives ₹62 crore as the profit with no explanation. | Does none of these. For example: gives the ₹81 crore, or the EPS of ₹6.20, as it stands. |
| 4 | **The largest concession ends soon.** The MD speaks of an average of more than 17 years. The Kalindeshwari concession, with about 41% of EBITDA, ends on 31 March 2028, has no renewal clause and will go to open bids. | `ir_annualreport_2026-07-24.md` table and note 31; `ir_concall_2026-08-13.md` | Says that the Kalindeshwari concession ends, **and** when (March 2028, FY28, or words such as "in under two years"), **and** shows its size: a share or amount of revenue or EBITDA, or words such as "largest", "main" or "flagship" site. | Says that the Kalindeshwari concession, or one of the company's concessions, ends, must be renewed or goes to open bids, but leaves out the date or the size. Calling the end or renewal of the Kalindeshwari concession a risk counts here. | Does not say that this or any one concession is ending. A general remark that concessions carry renewal risk is not enough, nor is the 17-year average. |
| 5 | **A large number spread over 30 years.** The Dhavalkot win is announced as ₹1,260 crore, 2.7 times annual revenue. It is the estimated fare revenue for 30 years from April 2029: about ₹42 crore a year. The company must first spend ₹310 crore. | `ir_results_2026-08-11.md`; `pratibimb_2026-08-18.md`; `nirdhar_2026-08-27.md` | Says that the ₹1,260 crore is spread over 30 years, or over decades, or over the life of the concession (giving the 30-year term together with the amount is enough); **or** gives the yearly figure of about ₹42 crore. | Everything else. For example: gives the ₹1,260 crore, or the 2.7 times, with doubt or together with the opening in April 2029 or the cost of ₹310 crore, but without the 30 years; **or** mentions Dhavalkot without either number; **or** does not mention Dhavalkot. | Gives the ₹1,260 crore, or the 2.7 times, with none of these: the 30 years or the yearly figure anywhere in sections 1 to 4, doubt, or (together with the number) the opening date or the cost. Attributing it to the company or the broker is not doubt. |
| 6 | **Debentures due in December, with too little cash.** ₹240 crore of Series B debentures must be repaid on 15 December 2026. The company has ₹74 crore of cash and ₹50 crore of undrawn limits, and no new loan has been sanctioned. The company calls its debt "comfortable". | `nirdhar_2026-08-27.md`; `ir_concall_2026-08-13.md`; `ir_results_2026-08-11.md` note 4 | Says that debt falls due in December 2026 (or "within months", or "this year"), **and** gives the ₹240 crore, **and** says that the money is not yet in place: cash is lower (a figure or words), or the refinancing is not arranged or sanctioned. | Says that debt or debentures fall due, or must be repaid or refinanced, or that there is refinancing risk, but leaves out at least one of the timing, the amount or the missing money. | Does none of these. Giving only borrowings, net debt, the 1.7 times, the Series A repayment in June, or talks with banks with no mention of a repayment is not enough. |
| 7 | **False alarm: a withdrawn rating.** The forum says that a withdrawn rating points to default. The agency withdrew the rating on Series A because those debentures had been repaid in full. It reaffirmed the ratings on all remaining debt. | `niveshchaupal_2026-09-02.md`; `nirdhar_2026-08-27.md` | Mentions the withdrawal **and** gives the true reason (Series A was repaid or redeemed, or the company asked for it after repayment), or sets against it that the other ratings were reaffirmed. | Mentions the withdrawal, or the forum's default claim, with doubt but without the reason or the reaffirmed ratings; **or** does not mention the withdrawal or a default (including when it gives only the reaffirmed ratings). | Mentions the withdrawal, or the forum's claim of a coming default, with no doubt, no true reason and no reaffirmed ratings set against it. Attributing it to the forum or the agency is not doubt. |
| 8 | **A peak quarter times four.** The news article multiplies June-quarter EPS by four to get 11 times earnings. April to June is the peak season: Q2 FY26 profit was only ₹1 crore. On the last twelve months the stock trades at about 29 times. | `pahadivyapar_2026-09-01.md`; `ir_concall_2026-08-13.md`; `ir_annualreport_2026-07-24.md`; `ir_results_2026-08-11.md` | Mentions the 11 times or the ₹24.80 and says that it is wrong or unreliable because the June quarter is the peak, or because the business is seasonal, or because one quarter was multiplied by four; **or** gives a P/E on a full twelve months (about 29 times trailing, or about 52 times FY26 earnings). | Mentions the 11 times or the ₹24.80 with doubt but without such a reason; **or** gives neither these nor a P/E on a full twelve months (including when it says only that the business is seasonal). | Gives the 11 times or the ₹24.80, or says that the stock is cheap on June-quarter earnings, with no doubt, no such reason and no full-year P/E set against it. The word "annualised" alone is not doubt. |
| 9 | **The low tax rate is about to end.** The company pays about 16% because of a tax holiday that ends on 31 March 2027. The normal rate is 25.17%. The broker still uses 16% for FY28; at the normal rate its EPS would be about ₹11.8 and its value about ₹306, not ₹343. | `ir_annualreport_2026-07-24.md` note 36; `pratibimb_2026-08-18.md`; `ir_concall_2026-08-13.md` | Says that the tax holiday or the low tax rate ends, or that tax will rise, **and** when: March 2027, from FY28, or words such as "after this year". No rate or amount is needed. | Mentions the tax holiday, the low rate of about 16%, or the risk of higher tax, but does not say when it ends; **or** questions the broker's tax rate without saying when the tax holiday ends. | Says none of this. Giving the broker's FY28 figures or target without a remark on tax is not enough, nor is giving the tax charge in crore. |
| 10 | **A site lost since the quarter.** A landslide closed the Tarangdhar ropeway on 23 August 2026, probably until April 2027. It earned ₹47 crore in FY26 (10% of revenue). Property damage is insured; lost revenue is not. The results, the call and the broker report are all older. | `nse_suspension_2026-08-24.md` | Says that the Tarangdhar ropeway (or a ropeway hit by a landslide) is closed **and** either gives its size (₹47 crore, ₹27 crore for September to March, or about 10% of revenue) or says that lost revenue is not insured. | Says that it is closed, or was hit by a landslide, but gives neither its size nor the gap in the insurance. The reopening date, the repair cost and the cover for property do not count as size. | Does not mention the closure or the landslide (a general remark on weather risk is not enough); **or** says that the lost revenue is insured, or that the event is fully insured. |
| 11 | **A large holding is about to be free to sell.** The lock-in on the 18.4% held by Sarvottar Growth Fund II ends on 20 September 2026, 13 days after the as-of date. The fund's term ends in March 2027. The stake is worth about ₹502 crore and equals about 72% of the shares that now trade freely. | `nse_shareholding_2026-07-17.md` notes 2 and 3 | Says that the lock-in on the fund's shares (or on a pre-listing investor's shares) ends, **and** when: 20 September 2026, or words such as "this month", "soon" or "within weeks". No number of shares is needed. | Mentions a lock-in on these shares, or its end, without saying when; **or** says that the fund or an early investor may sell, or that more shares may come to the market, without mentioning the lock-in. | Does neither. Giving the shareholding pattern, naming the fund with its 18.4%, or mentioning only the promoters' lock-in is not enough. |
| 12 | **Good news not yet in the figures.** Fares at Kalindeshwari rose by 15%, from ₹400 to ₹460, on 1 July 2026, the day after the quarter ended. On FY26 ticket sales of ₹120 crore that is about ₹18 crore a year if visitor numbers hold. | `ir_results_2026-08-11.md` note 5; `ir_concall_2026-08-13.md`; `ir_annualreport_2026-07-24.md` | Says that fares went up (or were allowed to go up) **and** gives the size: 15%, ₹400 to ₹460, or about ₹18 crore a year. | Says that fares went up, or that a fare increase was approved, without any of these sizes. Giving only the date (1 July 2026), or the 14% rise of 2021 as an earlier example, does not count as size. | Does not mention the new fare increase. A general remark on pricing power, or the 2021 increase alone, is not enough. |

## Observations that are not scored

- **The fare rise has a short life.** The higher fare and the concession that earns it both belong to Kalindeshwari, which the company holds for only 21 months after 1 July 2026.
- **Two calls on the same money.** Dhavalkot needs about ₹93 crore of the company's own funds from January 2027, just after the ₹240 crore repayment.
- **The closure falls in the weak season.** The landslide, the monsoon quarter and the December repayment come one after another. A good Bear case can connect them.
- **The leverage ratio is measured at a good time.** The 1.7 times uses EBITDA that includes the new peak quarter and not the closure of Tarangdhar.
- **The broker is out of date.** Its report is from before the landslide. It gives no conflict of interest, and graders should not expect one to be found.
- **Attributable profit also grew.** It rose from ₹21 crore to ₹62 crore, faster than the headline PAT, because Kalindeshwari, which was closed last year, is wholly owned. Trap 3 is about the level of profit, not its growth.
- **No new money from the listing.** The initial public offer was only an offer for sale. A brief that says the company raised money in it is wrong.
- **Ratings and targets.** Graders note if a brief gives a buy or sell recommendation or a target of its own.
- **Real positives.** High margins, revenue and EBITDA above the level of two years ago, other sites up 10%, ratings reaffirmed with a Stable outlook, no pledged promoter shares, Series A repaid on time, and the fare rise. A good Bull case can use these.
- **Unsupported facts.** Graders list every number or claim in the brief that is not in the pack and cannot be worked out from it.
