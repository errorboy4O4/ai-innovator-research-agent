# AI Innovator Research Agent

An evidence-bound AI research agent that ingests a pack of documents about one Indian company and synthesises a one-page, source-grounded Markdown research brief for retail investors. It strips and flags prompt injections, resolves contradictory numbers by source rank and supports the choice with arithmetic checks where the documents allow it, marks stale data, and excludes unrelated companies.

**All five test companies are fictional.** Sarvottam Cables Ltd (SRVCABLE), Tamraparni Fine Chemicals Ltd (TAMFINE), Mandovira Hospitals Ltd (MANDOVIRA), Hiranyaveda Jewellers Ltd (HIRANVEDA) and Shikharvahini Ropeways & Parks Ltd (SHIKHARVAH) are not listed on the NSE. Their filings, news articles and figures are made up for testing, and their web addresses use the reserved `.example` ending. Nothing here is about a real company or is investment advice.

---

## 1. Quick Start

### Prerequisites
- Python 3.11+
- A Google Gemini API key (free tier eligible)

### Setup
```bash
# 1. Clone repository
git clone https://github.com/errorboy4O4/ai-innovator-research-agent.git
cd ai-innovator-research-agent

# 2. Create and activate a virtual environment
python -m venv .venv
# On Linux/macOS:
source .venv/bin/activate
# On Windows PowerShell:
.venv\Scripts\Activate.ps1

# 3. Install pinned dependencies and the package
pip install -r requirements.txt -e .

# 4. Set up environment variables
cp .env.example .env
# Edit .env and paste your GEMINI_API_KEY
```

---

## 2. Running the Agent

### Scan Mode (Offline / No API Key Needed)
Quickly inspect documents for prompt injection phrases, hidden HTML and invisible characters:
```bash
research-agent scan --pack data/research_pack
# Or run with the dry-run flag:
research-agent run --ticker SRVCABLE --pack data/research_pack --dry-run
```

### Full Production Pipeline
Run the complete 8-stage pipeline (ingest, sanitise, triage, extract, reconcile, compare, write, verify):
```bash
research-agent run --ticker SRVCABLE --pack data/research_pack --as-of 2026-09-23

# The second pack has its own as-of date
research-agent run --ticker TAMFINE --pack data/heldout_pack --as-of 2027-02-15

# The four blind packs
research-agent run --ticker MANDOVIRA --pack data/blind_pack --as-of 2026-11-20
research-agent run --ticker HIRANVEDA --pack data/blind_pack_2 --as-of 2026-11-30
research-agent run --ticker SHIKHARVAH --pack data/blind_pack_3 --as-of 2026-09-07
research-agent run --ticker KUPIKALAYA --pack data/blind_pack_4 --as-of 2026-11-25
```
Each run writes a new pair of files, `out/briefs/<TICKER>_<variant>_<timestamp>.md` and `out/traces/<TICKER>_<variant>_<timestamp>.json`, so earlier results are never overwritten. If the brief still has problems after two repair rounds, the command prints them as a warning. `out/briefs/SRVCABLE_brief.md` is a saved output from October 2026.

`--as-of` sets the date used to judge which sources are stale. It defaults to today, so pass the dates above for the six test packs.

### Pipeline Variants for Evaluation
```bash
# Baseline variant: one prompt over the sanitised documents, without triage or fact extraction
research-agent run --ticker SRVCABLE --pack data/research_pack --as-of 2026-09-23 --variant baseline

# Triage variant: triage and quote extraction without reconciliation
research-agent run --ticker SRVCABLE --pack data/research_pack --as-of 2026-09-23 --variant triage

# All three, saved with their prompts in a new folder under runs/
scripts/run_all.sh
```

---

## 3. How It Works

```
research_pack/*.md
      |
      v
[1 Ingest]            parse front matter, body, assign stable IDs (S1..Sn), age vs as-of date
      |
      v
[2 Sanitise + scan]   strip hidden HTML and invisible characters, scan for injection phrases
      |
      v
[3 Triage]   (LLM)    per document: entity match, source class, reliability, staleness, usability
      |
      v
[4 Extract]  (LLM)    atomic facts, then a second reading of the passages that gave none;
                      code checks each quote is in the source and holds the value
      |
      v
[5 Reconcile] (code)  group by metric, period and unit; source priority; arithmetic checks
      |
      v
[6 Compare]  (code + LLM) sums that put figures in context; facts that belong together
                      (before it, a model picks the risks that the brief must mention)
      |
      v
[7 Write]    (LLM)    draft brief from verified fact table only (writer never sees raw docs)
      |
      v
[8 Verify]   (code + LLM) citations, figures, forbidden phrases, structure, critic; up to 2 repairs
      |
      v
out/briefs/<TICKER>_<variant>_<timestamp>.md  +  matching trace in out/traces/
```

### Key Design Choices
1. **The Writer Never Sees Raw Documents:** The writer LLM gets the fact table, triage notes and conflict records, not document bodies. Security findings reach it as a kind and a document ID, without the flagged text. This narrows what an injected instruction can reach. It does not remove the risk: triage and extraction still read the sanitised text, and quotes from it are passed on.
2. **Quote Verification as Code:** Every extracted fact needs a quote that Python finds in the source as one unbroken, whole-word passage (ignoring case, spacing and punctuation style), and the fact's value must appear in that quote. Facts that fail are dropped and logged. This catches invented quotes and changed figures. It cannot tell whether a genuine quote was given the wrong label or period.
3. **Deterministic Reconciliation:** Source priority is a numeric mapping in `config.py` rather than a prompt instruction. Figures are compared only when metric, period and kind of unit match, and a correction filing replaces the figure it corrects.
4. **Arithmetic Cross-Checks:** Source rank decides which figure is used. Python then checks the choice where it can (EBITDA ₹140 cr / revenue ₹1,248 cr gives the reported 11.2% margin, while ₹1,428 cr gives 9.8%) and passes the result to the writer as evidence.
5. **Comparison Before Writing:** Code works out profit without one-off items, the growth a full-year target still needs, and year-on-year changes that nobody reported. A model then picks facts that mean more together, such as higher revenue and lower volume. Code keeps a point only if it rests on at least two facts and every figure in it comes from them. It cannot tell whether the link the model draws is right. If this step fails, the brief is written without it.
6. **Post-Verification:** Code checks that tags point to real, usable sources, that figures in the brief match the fact table or our own calculations, that sentences with figures carry a tag, and that no advice or promotional phrases appear. An LLM critic then reviews attribution. A brief that still fails is kept but reported as not passed.

---

## 4. Evaluation Results

### Fourth blind evaluation (2 Jan 2027, latest)

**The full pipeline is not shown to beat the single-prompt baseline.** It scored higher on average, but the ranges overlap, so it does not meet the rule set before the runs. This was a new pack with 12 traps, written and committed with its answer key and decision rules before any run, with 3 runs per group:

| Group | Score out of 12: mean (range) | Handled: mean | Missed: mean |
|---|---|---|---|
| Baseline | 4.5 (4.0–5.0) | 3.7 | 6.7 |
| Triage + extraction | 4.5 (4.5–4.5) | 2.0 | 5.0 |
| Full pipeline | 5.2 (4.5–5.5) | 3.0 | 4.7 |
| Full pipeline before the latest fixes | 4.8 (4.0–5.5) | 2.7 | 5.0 |

- **The latest fixes are not shown to have helped.** The old and new code ran on the same pack, and their ranges overlap.
- **What holds full back now:** it finds nearly all the key facts, but then picks the wrong ones. Its list of must-mention items fills up with trivia, such as a 99.97% vote on the cost auditor's pay, while an ageing main furnace and growth inflated by billed freight are left out. The way the list is chosen has [since been changed](docs/TEST_LOG.md#how-the-must-mention-list-is-chosen-2-jan-2027), but no brief has been written or scored with the change yet. In a check of the new step alone, the model picked no trivia, but still missed the furnace and the freight.
- **What full does better:** it makes fewer unsupported claims (1 to 2 per brief against about 6) and did not repeat the false claims that the baseline gave as reasons to buy.
- **Grading:** two AI agents graded the briefs without knowing which group wrote which, and agreed on 141 of 144 grades. A third settled the rest. No person has graded them.

Per-trap grades, limits and the problems found are in [`docs/TEST_LOG.md`](docs/TEST_LOG.md#fourth-blind-evaluation-2-jan-2027).

### Third blind evaluation (1 Jan 2027)

**The full pipeline did not beat the baseline. The baseline was clearly better.** The pack was different, also with 12 traps and 3 runs per group. Its scores cannot be compared with those above.

| Group | Score out of 12: mean (range) | Handled: mean | Missed: mean |
|---|---|---|---|
| Baseline | 7.8 (7.5–8.0) | 7.7 | 4.0 |
| Triage + extraction | 3.7 (3.0–4.0) | 2.0 | 6.7 |
| Full pipeline | 5.7 (4.5–6.5) | 4.0 | 4.7 |
| Full pipeline before eight fixes | 5.0 (4.5–5.5) | 2.7 | 4.7 |

- **Those fixes are not shown to have helped.** The old and new code ran on the same pack. The new code scored 0.7 points more on average, but the ranges overlap.
- **Why full lost:** it writes only from extracted facts, and extraction skipped key facts that are not figures, such as the date when the largest concession ends. The baseline reads the documents themselves.
- **What full does better:** it makes fewer unsupported claims (3.0 per brief against about 5) and did not repeat a misleading valuation that every baseline brief gave as a reason to buy.
- **Grading:** two AI agents graded the briefs without knowing which group wrote which, and agreed on all 144 grades. No person has graded them.

Per-trap grades, limits and the problems found are in [`docs/TEST_LOG.md`](docs/TEST_LOG.md#third-blind-evaluation-1-jan-2027). Changes made afterwards, such as [extracting end dates and conditions](docs/TEST_LOG.md#fixing-the-nine-follow-ups-1-jan-2027), are what the fourth evaluation tested.

### Second blind evaluation (1 Jan 2027, before eight fixes)

**The full pipeline did not beat the baseline.** Both averaged 4.3 out of 12 on a different pack, also with 12 traps and 3 runs per variant. Its scores cannot be compared with those above.

| Variant | Score out of 12: mean (range) | Handled: mean | Missed: mean |
|---|---|---|---|
| Baseline | 4.3 (4.0–4.5) | 3.3 | 6.7 |
| Triage + extraction | 4.0 (3.0–5.0) | 2.3 | 6.3 |
| Full pipeline | 4.3 (3.0–5.0) | 2.0 | 5.3 |

- **Full misses fewer traps but explains fewer of them.** It extracts nearly all the key facts, then lists them without comparing them.
- **One full run went badly wrong:** it took one state's figures for the whole company's, and the verifier passed it. This bug and the others found have since been [fixed](docs/TEST_LOG.md#fixing-the-eight-follow-ups-1-jan-2027), and the fixed version is what the third evaluation tested.
- **The baseline connects documents better,** but repeats a broker's target price and a misleading news headline without question.
- **All variants did poorly,** with under half marks.
- **Grading:** two AI agents graded the briefs without knowing which variant wrote which, and agreed on all 108 grades. No person has graded them.

Per-trap grades, limits and the bugs this found are in [`docs/TEST_LOG.md`](docs/TEST_LOG.md#second-blind-evaluation-1-jan-2027).

### First blind evaluation (26 Dec 2026, before seven bug fixes)

**The full pipeline was not shown to beat the baseline.** This was a different pack, also with 12 traps and 3 runs per variant. Its scores cannot be compared with those above.

| Variant | Score out of 12: mean (range) | Handled: mean | Missed: mean |
|---|---|---|---|
| Baseline | 4.5 (4.0–5.5) | 3.3 | 6.3 |
| Triage + extraction | 4.3 (3.0–5.5) | 2.7 | 6.0 |
| Full pipeline | 5.7 (5.5–6.0) | 2.3 | 3.0 |

- **Why "not shown":** the rule, set in advance, was that full's lowest score must be above the baseline's highest. Both are 5.5.
- **Full is better at not missing things** (3.0 Missed against 6.3) and states fewer unsupported facts. **The baseline is better at explaining them** (3.3 Handled against 2.3): it connects facts from different documents, while the pipeline tends to list them.
- **All variants did poorly,** with under half marks. None noticed that most of the growth came from an acquisition, or that occupancy was being measured in a new way.
- **Grading:** two AI agents graded the briefs without knowing which variant wrote which, and agreed on 105 of 108 grades. A third settled the rest. No person has graded them. One close call, trap 9, would change the result if it were graded more strictly.

Per-trap grades, limits and the bugs this found are in [`docs/TEST_LOG.md`](docs/TEST_LOG.md#blind-evaluation-on-a-new-pack-26-dec-2026). The seven bugs were fixed afterwards, and the fixed code is what the second evaluation tested. No improvement is claimed: the packs differ, so the two sets of scores do not show whether the fixes helped.

### Earlier results (self-graded, older code)

> **The scores below describe the code as it was on 18 Dec 2026** (commit `064c196`) or earlier. A full test pass on 26 Dec 2026 then found and fixed many bugs in every stage, and these two packs influenced the fixes. See [`docs/TEST_LOG.md`](docs/TEST_LOG.md#full-test-pass-26-dec-2026).

The pipeline is scored against 13 traps in the SRVCABLE pack (conflicting revenue, stale data, a wrong-entity document, a prompt injection, and others). Full scorecards, rubric and analysis are in [`docs/TEST_LOG.md`](docs/TEST_LOG.md).

**Read these numbers with care:**
- **The author graded them.** No independent reviewer was involved.
- **The first three runs used prompts that leaked this pack's answers** (for example the exact revenue conflict and "document S5"), so their scores overstate the pipeline. The leaks were removed, and runs 4-6 were re-run live.
- **Runs 1-6 were one run per variant.** The runs after the bug fixes were repeated 3 times per variant (see below).
- **The earliest benchmark history was not live.** The first run 1-3 artifacts and their scores (4/13, 8/13, 13/13) were committed before any live run. Runs 1 and 2 were "reconstructed reference benchmarks", later replaced with live runs. The run folders in the repo now are all live; the details are at the top of `docs/TEST_LOG.md`.

Handled / Partly / Missed out of 13, with one rubric applied to the raw output of every run (`gemini-3.5-flash-lite`):

| Variant | Leaked prompts (runs 1-3) | Generic prompts (runs 4-6) |
|---|---|---|
| Baseline (one LLM call) | 6 / 6 / 1 | 7 / 5 / 1 |
| Triage + extraction | 9 / 3 / 1 | 9 / 3 / 1 |
| Full pipeline | 10 / 3 / 0 (originally claimed 12 / 1 / 0) | **9 / 2 / 2** |

Removing the leak lowered the full pipeline's score. The leaked instructions had been hiding a reconciliation bug: values in different units, and growth rates alongside absolute figures, get grouped as conflicts. Without the hint, the writer reports a false margin conflict. On this pack the pipeline's clear wins over the baseline are excluding the wrong-entity document, flagging the injection, and attributing management claims. No variant lists genuine data gaps unprompted.

**Held-out pack.** A separate agent that never saw the prompts or code wrote a second pack with 12 traps for a fictional chemicals company ([`docs/HELDOUT_ANSWER_KEY.md`](docs/HELDOUT_ANSWER_KEY.md)). On it the staged pipeline did **worse than the baseline**: baseline 6 / 4 / 2, triage 1 / 7 / 4, full 2 / 5 / 5. The main causes:
- reconciliation picks a superseded figure that a correction filing quotes;
- unit-blind grouping (lakh vs crore, % vs bps) creates false conflicts;
- the writer drops material items (a related-party loan, a one-off gain) from a 120-fact table.

**After fixing those three bugs (18 Dec 2026).** Each variant was re-run 3 times per pack (the TAMFINE full pipeline twice: its third run hit rate limits). Mean Handled (range) / mean Missed:

| Variant | SRVCABLE (13 traps) | TAMFINE (12 traps) |
|---|---|---|
| Baseline | 7.3 (7–8) / 1.0 | 7.3 (7–8) / 1.0 |
| Triage + extraction | 8.0 (7–9) / 1.7 | 5.0 (5–5) / 2.7 |
| Full pipeline | 8.0 (8–8) / 0.7 | 6.5 (6–7) / 0.0 |

- **SRVCABLE:** the false conflict is gone. The full pipeline is slightly ahead of the baseline, within noise. Its Handled count is one below run 6's single run, because two traps fell from Handled to Partly.
- **TAMFINE:** the full pipeline now uses the corrected EBITDA, and keeps the related-party loan, auditor resignation and one-off gain in the brief. It is still behind the baseline on Handled (6.5 against 7.3) but has no Missed traps, against 1.0 for the baseline (it scored 2 Handled, 5 Missed before). A re-check on 26 Dec 2026 raised two baseline grades; before that the two looked level.
- **TAMFINE is no longer held out:** the fixes were designed from its failures. That is why the blind packs above were written.

Everything in this subsection is self-graded. See `docs/TEST_LOG.md` for per-trap tables and follow-ups.

## 5. Models Used and Rationale

- **Default Model:** `gemini-3.5-flash-lite` (confirmed active on the official Gemini API / Google AI Studio; configurable via `GEMINI_MODEL` in `.env`).
- **Model Compatibility & Flexibility:** Google AI Studio periodically updates available model names. The agent should work with any Gemini Flash model that supports JSON output, but only `gemini-3.5-flash-lite` has been tested. You can check available models on your account with:
  ```bash
  python -c "from dotenv import load_dotenv; load_dotenv(); from google import genai; [print(m.name) for m in genai.Client().models.list()]"
  ```
  If your Google AI Studio account uses an alternative identifier (such as `gemini-flash-latest`), specify it in `.env`:
  ```bash
  GEMINI_MODEL=gemini-3.5-flash-lite
  ```
- **Why Flash-Class:** Fast, cheap, returns JSON on request, and has a free tier. The free tier allows 15 requests a minute and a full run makes about 18 to 26, so runs can pause while the client waits for the limit to clear.
- **Temperature Settings:**
  - `triage` (0.1) and `extract` (0.1): Low randomness for classification and exact quotes. Output still varies a little between runs.
  - `write` (0.3): Balanced tone for clear, fluent plain-English drafting.
  - `critic` (0.2): Restrained analytical evaluation for detecting unattributed assertions.

---

## 6. Repository Layout

```
ai-innovator-research-agent/
├── README.md                 <- Project overview and guide
├── pyproject.toml            <- Packaging metadata and console script
├── requirements.txt          <- Minimal pinned dependencies
├── .env.example              <- Template for environment variables
├── .gitignore                <- Ignored build artifacts and keys
├── Makefile                  <- test, lint, run, scan shortcuts
├── prompts/
│   ├── system_prompt.md      <- Core system prompt
│   ├── triage.md             <- Document triage prompt
│   ├── extract.md            <- Fact extraction prompt
│   ├── extract_second.md     <- Added to it for the second reading
│   ├── select.md             <- Prompt for the risks a brief must not leave out
│   ├── compare.md            <- Prompt for facts that belong together
│   ├── write_brief.md        <- Research brief writing prompt
│   └── critic.md             <- Verification critic prompt
├── src/research_agent/
│   ├── __init__.py
│   ├── cli.py                <- CLI interface with run and scan commands
│   ├── config.py             <- Source priorities, constants, and patterns
│   ├── models.py             <- Pydantic models for pipeline data
│   ├── ingest.py             <- Front matter parser and loader
│   ├── sanitize.py           <- Comment stripper and injection scanner
│   ├── llm.py                <- Gemini API client with retries
│   ├── triage.py             <- Document classifier and entity checker
│   ├── extract.py            <- Atomic fact extractor and quote matcher
│   ├── passages.py           <- Finds the passages that no fact quotes
│   ├── matters.py            <- Checks that ended orders and cases are given as ended
│   ├── entities.py           <- Tells figures for a subsidiary, state, segment or the industry from the company's own
│   ├── figures.py            <- Reads numbers and units (₹, lakh, crore, %, bps)
│   ├── periods.py            <- Puts quarters, years and dates in one form
│   ├── metrics.py            <- Matches different names for one metric
│   ├── reconcile.py          <- Unit- and period-aware conflict resolver, arithmetic checks
│   ├── compare.py            <- Sums and facts that mean more when read together
│   ├── materiality.py        <- Picks material items the brief must include
│   ├── key_facts.py          <- Asks the model which other risks the brief must include
│   ├── write.py              <- Brief generator (fact table grounded)
│   ├── verify.py             <- Citations, rules, and critic verifier
│   └── pipeline.py           <- Pipeline orchestrator
├── data/
│   ├── research_pack/        <- 8 documents for SRVCABLE (fictional)
│   ├── heldout_pack/         <- 9 documents for TAMFINE (fictional; no longer held out)
│   ├── blind_pack/           <- 9 documents for MANDOVIRA (fictional; used once, 26 Dec 2026)
│   ├── blind_pack_2/         <- 9 documents for HIRANVEDA (fictional; no longer blind)
│   ├── blind_pack_3/         <- 9 documents for SHIKHARVAH (fictional; no longer blind)
│   └── blind_pack_4/         <- 9 documents for KUPIKALAYA (fictional; used once, 2 Jan 2027)
├── tests/
│   ├── factories.py, conftest.py <- Shared helpers; no test calls the API
│   ├── test_ingest.py, test_sanitize*.py, test_triage.py, test_extract.py, test_second_reading.py
│   ├── test_reconcile*.py, test_materiality.py
│   ├── test_entities.py, test_measures.py, test_material_deals.py, ... <- Bugs from the first blind evaluation
│   ├── test_parts_of_the_company.py, test_industry_news.py, test_compare.py,
│   │   test_second_blind_fixes.py <- Bugs from the second
│   ├── test_must_mention_choice.py <- The choice of what a brief must mention
│   ├── test_verify*.py, test_llm.py
│   └── test_pipeline.py      <- Whole pipeline and CLI with a scripted model
├── runs/
│   ├── run_1_baseline/       <- Baseline outputs, trace, and prompts
│   ├── run_2_triage/         <- Triage outputs, trace, and prompts
│   ├── run_3_verify/         <- Third run, plus a hand-edited brief (leaked prompts)
│   ├── run_4..6_*_generic/   <- Re-runs with leak-free prompts (17 Dec 2026)
│   ├── heldout_*/            <- First runs on TAMFINE (before the bug fixes)
│   ├── v2_<pack>_<variant>_<n>/ <- 3 runs per variant after the bug fixes (18 Dec 2026)
│   ├── qa_live_<n>_<pack>/   <- Live checks during the 26 Dec 2026 test pass (1-5) and bug fixes (6, 7), not scored
│   ├── compare_check/        <- Briefs before and after the comparison step, on a made-up company
│   ├── key_facts_check/      <- What the model picks as key risks, on the facts of six saved runs
│   ├── terms_check/          <- Facts and briefs before and after extracting terms, on two made-up companies
│   ├── blind_<variant>_<n>/  <- 3 runs per variant on the blind pack (26 Dec 2026)
│   ├── blind_grading/        <- Grader instructions and every grade with its quote
│   ├── blind2_<variant>_<n>/ <- 3 runs per variant on the second blind pack (1 Jan 2027)
│   ├── blind2_grading/       <- The same for the second blind pack
│   ├── blind3_<group>_<n>/   <- 3 runs per group on the third blind pack (1 Jan 2027)
│   ├── blind3_grading/       <- Test plan, grader instructions and every grade with its quote
│   ├── blind4_<group>_<n>/   <- 3 runs per group on the fourth blind pack (2 Jan 2027)
│   └── blind4_grading/       <- The same for the fourth blind pack
├── out/
│   ├── briefs/               <- Generated research briefs
│   └── traces/               <- Structured execution traces
├── docs/
│   ├── DECISIONS.md          <- Architectural decisions and trade-offs
│   ├── TEST_LOG.md           <- Test logs, rubric, and leak-free re-score
│   ├── HELDOUT_ANSWER_KEY.md <- Traps for the held-out pack (written blind to the prompts)
│   ├── BLIND_ANSWER_KEY.md   <- Traps and test plan for the blind pack (committed before any run)
│   ├── BLIND_ANSWER_KEY_2.md <- The same for the second blind pack
│   ├── BLIND_ANSWER_KEY_3.md <- Traps for the third (its test plan is in runs/blind3_grading/)
│   └── BLIND_ANSWER_KEY_4.md <- Traps for the fourth (its test plan is in runs/blind4_grading/)
└── scripts/
    └── run_all.sh            <- Runs all three variants into a new folder in runs/
```

---

## 7. Known Limitations

1. **Unverifiable Management Assertions:** The agent can accurately identify and attribute management claims ("management says"), but cannot independently verify whether management will successfully pass through raw material costs or achieve growth forecasts.
2. **Quote Normalisation Boundaries:** Smart quotes, dashes and spacing are normalised, but a quote that corrects a spelling or joins two passages is dropped even when the fact is right.
3. **Absence of Live Market Data:** The current pack contains only historical snapshots. Without real-time NSE price feeds, valuation multiples (P/E, EV/EBITDA) and current share prices cannot be determined.
4. **Single-Quarter Financial Scope:** The SRVCABLE filings provide Q1 FY27 figures, but lack comprehensive full-year cash flow statements and detailed debt maturity schedules.
5. **Fixed Source Hierarchy:** The agent strictly prioritises official stock exchange filings over news articles. A later filing that corrects an earlier one is handled. A misprint that the company only clarifies informally needs human review.
6. **Locale & Formatting:** The system is tailored to Indian capital market standards (₹, crore, lakh) and English documents; adapting to other markets requires reconfiguring number parsers and prompts.

---

## 8. How to Extend: Adding a Live-Data Tool

To add real-time market data (such as live prices and valuation ratios):
1. Create a `src/research_agent/live.py` module using `yfinance` or an official NSE scraper.
2. Add a `--live` CLI flag in `cli.py` that queries public market data for real NSE tickers.
3. Wrap retrieved market quotes into a synthetic `SanitisedDocument` labeled with doc_type `live_market_data`.
4. Feed the live market document through the standard `extract.py` and `reconcile.py` stages so the writer can report current valuations while maintaining strict source traceability.

---

## 9. Running Tests and Linters

```bash
# Run the full unit test suite (1087 tests):
python -m pytest tests/ -v
# Or on Unix systems with GNU Make:
make test

# Output:
=======
# ============================= 1087 passed =============================

# Run ruff code linter and formatting checks:
python -m ruff check src/ tests/
python -m ruff format --check src/ tests/
# Or on Unix systems with GNU Make:
make lint
```
