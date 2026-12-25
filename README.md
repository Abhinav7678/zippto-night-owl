# Zippto Night Owl

Reproducible, AI-assisted analysis of late-night delivery economics and a
randomized free-delivery offer. **Start with [START_HERE.md](START_HERE.md).**

## Delivery status

Code, processed data, SQL, a Streamlit dashboard and a PDF report are included.

**Live dashboard:** [Open Zippto Night Owl](https://zippto-night-owl-ony8haxxdpj6mbosugsvdd.streamlit.app)

**Report:** [View the PDF report](report/Zippto_Night_Owl_Report.pdf)

The dashboard is deployed on Streamlit Community Cloud. Access was verified
in a fresh incognito session without signing in.

## Results and an important accounting ambiguity

- Clean delivered orders: **316,981**.
- Since launch: **173,726**, of which **29,343** are night orders (**16.89%**).
- Night/day AOV: **INR 475.08 / INR 575.30**.
- Primary night/day contribution per order: **INR -21.52 / INR 97.17**.
- Free-delivery night frequency lift: **14.85%**, but lower variable contribution/user.

The primary model follows the supplied cost note exactly:
`0.22 * (GMV - discount) + delivery fee`. The note does not specify how refunds
affect contribution, so we disclose rather than conceal the ambiguity. Applying
refunds to the retained goods-margin base gives **INR -24.36/night order**; a
full-refund cash-loss stress case gives **INR -34.44/night order**. These are
sensitivities, not interchangeable headline answers. The conclusion about
full-cost night losses is stable.

## Requirement map

| Requirement | Implementation |
|---|---|
| M1 | `src/build_analysis.py`; quality audit, sequential reconciliation and input hashes |
| M2 | `src/economics.py`; full store-night calendar, city/band summaries and sensitivity |
| M3 | `analysis/answers.sql`; `answers.csv` contains answer, SQL and query result |
| M4 | `src/extended_analysis.py`; balance, compliance, user-level tests, intervals, novelty |
| M5 | `app.py`; six KPIs, four filters, city/store/order drill-down and downloads |
| M6 | First page of `report/Zippto_Night_Owl_Report.pdf`; generated from data |
| M7 | Report and AI judgment tab; actual AI mistake and verification boundaries |
| Bonus | Daytime comparisons, four-week night forecast and predefined-query Ask the Data |

## Bonus features

**Night forecast:** forecasts delivered night orders across all four cities for
23 November-20 December 2026 (the four weeks after the study, not after today's date).
`src/forecast.py` compares a last-week baseline with a recent four-week mean.
Rolling-origin validation starts with four training weeks and holds each future
target out of its own training window. Lowest one-week MAE selects the method;
ties favour the baseline. Horizon-specific scores and fold details are included.
The baseline wins: one-week MAE **55.00** orders versus **89.125** for the recent
mean. It forecasts **3,538 orders/week**, **14,152** over four weeks. This does
not demonstrate an improvement over the baseline; the baseline is the final model.

The 80%/95% weekly prediction ranges are model-based, not calibrated guarantees.
The baseline assumes a no-drift random walk with Gaussian independent increments;
the mean model assumes independent Gaussian recent levels. There are only eight
weeks, four one-step validation origins and one four-step origin. Model selection
uses those same folds, so this is not a separate final test. No holiday, capacity
or changed-promotion effects are identified. Forecasts assume the existing
store-hours and fee-waiver mix, not the memo's proposed policy. Do not sum weekly
interval bounds to obtain a total prediction interval.

**Ask the Data:** a deterministic chat for the 12 approved SQL questions, not an
open-ended LLM. Select a question, type `Q1`-`Q12`, or its exact wording. The app
executes the corresponding query from `analysis/answers.sql` and shows the result,
scope and SQL. Unsupported questions and added filters are rejected, not guessed.
No external API/key, generated SQL or user-input SQL is used. The chat is
study-wide regardless of sidebar filters and retains only 10 session messages.

After uploading this revision, check both new tabs and downloads in fresh incognito.

## Run (Python 3.12 tested)

```bash
python -m venv .venv
```

Activate on Windows PowerShell: `.\.venv\Scripts\Activate.ps1`.
On macOS/Linux: `source .venv/bin/activate`.
If activation is blocked, invoke `.venv\Scripts\python.exe` directly on Windows.

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run app.py
```

Processed files are included so the dashboard needs no raw-data download.
Pinned versions are the versions tested in the development environment.
To regenerate only the forecast from processed data: `python -m src.forecast`.

## Reproduce from the original challenge files

Extract the original CSV/JSON files to `data/raw/`, keeping the original names
(`orders.csv`, not `orders-1.csv`). Raw files are ignored by Git. Then:

```bash
python src/build_analysis.py --input-dir data/raw --output-dir data/processed
python report/generate_report.py
python -m pytest -q
```

The script verifies dimension keys, sources, required delivered-order values,
duplicate consistency, refund links, signs, timing and assignment coverage before
writing data. Input SHA-256 hashes
are in `data/processed/input_checksums.json`. Data provenance is the challenge
dataset, not generated/mock observations.

For SQL alone, execute `analysis/answers.sql` with DuckDB from the repository root.
Alternatively: `python -m src.sql_answers`. All twelve queries are reconciled
against independent pandas calculations in `tests/test_revision.py`.

## Definitions and cautions

- Night: `00:00 <= IST order time < 04:00`. Launch: 28 September 2026.
- Observation dates: 3 August–22 November 2026 (16 weeks).
- Refund metrics use the original order cohort, even if posted after the observation end.
- Headline contribution follows the supplied cost-sheet formula; alternative
  refund treatments are reported as sensitivity scenarios.
- No fabricated margin/AOV/on-time/repeat percentages for empty selections: N/A.
- Filters affect Overview and Unit economics; experiment/answer tabs are fixed.
- Experiment uses all assigned users, not only purchasers.
- City and hour-band economics retain empty-store-night costs. Costs of occupied
  store-nights are allocated before group filtering. Empty-night group costs use
  assigned-user shares. Allocated group margin is descriptive.
- Primary experiment economics is variable contribution/user. Shared capacity can
  cause interference, and fixed costs may not be avoidable. AOV uses user-clustered
  ratio inference. Confidence intervals are exploratory and not multiplicity-adjusted.
- Night-user/daytime comparisons are observational; assignment-based daytime
  comparisons estimate the effect of the waiver, not of becoming a night user.
- Contribution excludes unlisted overhead: it is not company-wide net profit.

## Validation scope

Tests exercise all 12 SQL answers, accounting reconciliation, IST/launch boundaries,
synthetic zero-order store-nights, and Streamlit widgets including empty filters.
Bonus tests cover chronological forecast splits, interval arithmetic, zero-order
weeks, all approved question results, unsupported input and both tab interactions.
PDF inspection checks that the memo fits one page. These are local checks,
not proof of public availability or agreement with a hidden answer key.
Hosted secret-scanning, CodeQL and coordinated review tools were unavailable in
this session; no pass is claimed for those services.

The MIT license covers project code. The supplied challenge data retains its
original ownership/terms; the license does not relicense third-party data.
The submitter must review permitted publication and understand the work before submission.
