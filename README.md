# AI Research Agent (Super Investing Take-Home Assignment)

An evidence-bound AI research agent that ingests a pack of documents about one Indian company and synthesises a one-page, source-grounded Markdown research brief for retail investors. It defends against prompt injections, resolves contradictory numbers using source hierarchies and arithmetic cross-checks, discounts stale data, and excludes unrelated corporate entities.

**Both test companies are fictional.** Sarvottam Cables Ltd (SRVCABLE) and Tamraparni Fine Chemicals Ltd (TAMFINE) are not listed on the NSE. Their filings, news articles and figures are made up for testing, and their web addresses use the reserved `.example` ending. Nothing here is about a real company or is investment advice.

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
Quickly inspect documents for prompt injection phrases, HTML comments, and hidden zero-width characters:
```bash
research-agent scan --pack data/research_pack
# Or run with the dry-run flag:
research-agent run --ticker SRVCABLE --pack data/research_pack --dry-run
```

### Full Production Pipeline
Run the complete 7-stage pipeline (triage, extract, reconcile, write, verify, critic):
```bash
research-agent run --ticker SRVCABLE --pack data/research_pack --as-of 2026-09-23 --variant full
```
Outputs are written to `out/briefs/SRVCABLE_brief.md` and `out/traces/SRVCABLE_<timestamp>.json`.

### Pipeline Variants for Evaluation
```bash
# Baseline variant: single raw prompt without triage or fact extraction
research-agent run --ticker SRVCABLE --pack data/research_pack --variant baseline

# Triage variant: triage and quote extraction without reconciliation
research-agent run --ticker SRVCABLE --pack data/research_pack --variant triage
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
[2 Sanitise + scan]   strip HTML comments, scan for injection phrases, record findings
      |
      v
[3 Triage]   (LLM)    per document: entity match, source class, reliability, staleness, usability
      |
      v
[4 Extract]  (LLM)    atomic facts with supporting quotes; verified in code as substrings
      |
      v
[5 Reconcile] (code)  group by (metric, period), source priority rules, arithmetic checks
      |
      v
[6 Write]    (LLM)    draft brief from verified fact table only (writer never sees raw docs)
      |
      v
[7 Verify]   (code + LLM) citation check, forbidden phrases, structure, critic repair loop
      |
      v
out/briefs/<TICKER>_brief.md  +  out/traces/<TICKER>_<timestamp>.json
```

### Key Design Choices
1. **The Writer Never Sees Raw Documents:** The writer LLM gets the verified fact table, triage notes and conflict records, not document bodies. This narrows what an injected instruction can reach. It does not remove the risk: the writer payload's security-findings block still quotes up to 200 characters of each flagged passage (see `docs/DECISIONS.md` §2).
2. **Quote Verification as Code:** Every extracted atomic fact requires an exact quote that Python verifies as a case-insensitive substring in the source body, instantly dropping hallucinated claims.
3. **Deterministic Reconciliation:** Source priority is defined as a concrete numeric mapping in `config.py` rather than loose prompt guidelines, allowing conflicting numbers to be compared systematically.
4. **Arithmetic Cross-Checks:** Python verifies mathematical relationships (such as calculating that EBITDA ₹140 cr / Revenue ₹1,248 cr equals the reported 11.2% margin, while ₹1,428 cr yields 9.8%) to resolve data contradictions with evidence.
5. **Multi-Layered Post-Verification:** Code checks validate citation resolution, ensure every sentence in the core sections has a source tag, and prohibit promotional buzzwords before an LLM critic audits attribution.

---

## 4. Evaluation Results (Self-Graded)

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
| Baseline | 7.3 (7–8) / 1.0 | 6.7 (6–7) / 1.0 |
| Triage + extraction | 8.0 (7–9) / 1.7 | 5.0 (5–5) / 2.7 |
| Full pipeline | 8.0 (8–8) / 0.7 | 6.5 (6–7) / 0.0 |

- **SRVCABLE:** the false conflict is gone. The full pipeline is slightly ahead of the baseline, within noise. Its Handled count is one below run 6's single run, because two traps fell from Handled to Partly.
- **TAMFINE:** the full pipeline now uses the corrected EBITDA, and keeps the related-party loan, auditor resignation and one-off gain in the brief. It ties the baseline on Handled and has no Missed traps (it scored 2 Handled, 5 Missed before).
- **TAMFINE is no longer held out:** the fixes were designed from its failures. A fresh blind pack is the next step.

All of this is still self-graded. See `docs/TEST_LOG.md` for per-trap tables and follow-ups.

## 5. Models Used and Rationale

- **Default Model:** `gemini-3.5-flash-lite` (confirmed active on the official Gemini API / Google AI Studio; configurable via `GEMINI_MODEL` in `.env`).
- **Model Compatibility & Flexibility:** Google AI Studio periodically updates available model names. The agent works seamlessly with any Gemini Flash model supporting structured JSON schema. You can check available models on your account with:
  ```bash
  python -c "from google import genai; [print(m.name) for m in genai.Client().models.list() if 'gemini' in m.name]"
  ```
  If your Google AI Studio account uses an alternative identifier (such as `gemini-flash-latest` or `gemini-3.8-flash`), simply specify it in `.env`:
  ```bash
  GEMINI_MODEL=gemini-3.5-flash-lite
  ```
- **Why Flash-Class:** Fast inference, robust structured JSON schema support (`response_schema`), generous free-tier quotas, and low latency across multi-step pipeline iterations.
- **Temperature Settings:**
  - `triage` (0.1) and `extract` (0.1): Minimal randomness for deterministic classification and exact quote matching.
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
│   ├── system_prompt.md      <- Core system prompt (required standalone file)
│   ├── triage.md             <- Document triage prompt
│   ├── extract.md            <- Fact extraction prompt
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
│   ├── reconcile.py          <- Unit- and period-aware conflict resolver, arithmetic checks
│   ├── materiality.py        <- Picks material items the brief must include
│   ├── write.py              <- Brief generator (fact table grounded)
│   ├── verify.py             <- Citations, rules, and critic verifier
│   └── pipeline.py           <- Pipeline orchestrator
├── data/
│   ├── research_pack/        <- 8 documents for SRVCABLE (fictional)
│   └── heldout_pack/         <- 9 documents for TAMFINE (fictional; no longer held out)
├── tests/
│   ├── test_ingest.py        <- Tests for parser and file loading
│   ├── test_sanitize.py      <- Tests for injection detection & cleaning
│   ├── test_reconcile.py     <- Tests for conflict priority and math
│   ├── test_reconcile_units.py, test_reconcile_corrections.py, test_materiality.py
│   │                         <- Regression tests for the 18 Dec bug fixes
│   └── test_verify.py        <- Tests for citation and phrase checks
├── runs/
│   ├── run_1_baseline/       <- Baseline outputs, trace, and prompts
│   ├── run_2_triage/         <- Triage outputs, trace, and prompts
│   ├── run_3_verify/         <- Final run outputs, trace, and prompts
│   ├── run_4..6_*_generic/   <- Re-runs with leak-free prompts (17 Dec 2026)
│   ├── heldout_*/            <- First runs on TAMFINE (before the bug fixes)
│   └── v2_<pack>_<variant>_<n>/ <- 3 runs per variant after the bug fixes (18 Dec 2026)
├── out/
│   ├── briefs/               <- Generated research briefs
│   └── traces/               <- Structured execution traces
├── docs/
│   ├── DECISIONS.md          <- Architectural decisions and trade-offs
│   ├── TEST_LOG.md           <- Test logs, rubric, and leak-free re-score
│   ├── HELDOUT_ANSWER_KEY.md <- Traps for the held-out pack (written blind to the prompts)
│   ├── RECORDING_SCRIPT.md   <- Timed script for the screen recording
│   └── SUBMISSION.md         <- Ready-to-paste submission form text
└── scripts/
    └── run_all.sh            <- Shell runner for all three variants
```

---

## 7. Known Limitations

1. **Unverifiable Management Assertions:** The agent can accurately identify and attribute management claims ("management says"), but cannot independently verify whether management will successfully pass through raw material costs or achieve growth forecasts.
2. **Quote Normalisation Boundaries:** Substring quote matching catches outright fabrications, but subtle transcription discrepancies (such as smart quotes or minor OCR misspellings) can cause genuine quotes to be dropped.
3. **Absence of Live Market Data:** The current pack contains only historical snapshots. Without real-time NSE price feeds, valuation multiples (P/E, EV/EBITDA) and current share prices cannot be determined.
4. **Single-Quarter Financial Scope:** The SRVCABLE filings provide Q1 FY27 figures, but lack comprehensive full-year cash flow statements and detailed debt maturity schedules.
5. **Fixed Source Hierarchy:** The agent strictly prioritises official stock exchange filings over news articles. If a filing itself contains a misprint or clerical error that the company only clarifies later in an informal press statement, human review is needed to override the priority rule.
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
# Run the full unit test suite (54 tests):
python -m pytest tests/ -v
# Or on Unix systems with GNU Make:
make test

# Output:
# ============================= 54 passed ==============================

# Run ruff code linter and formatting checks:
python -m ruff check src/ tests/
python -m ruff format --check src/ tests/
# Or on Unix systems with GNU Make:
make lint
```
