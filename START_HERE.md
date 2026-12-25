# Start here: sequential submission guide

The mandatory dashboard is deployed. This revision adds two bonus tabs; upload
the changes and verify those tabs on the hosted app before submission.

## 1. Download and inspect

Extract the revised ZIP. Do not upload the ZIP itself as your project.
Read `README.md` and the PDF. Understand the primary refund assumption and its
sensitivity before choosing what to submit. Treat AI assistance openly.

## 2. Run it on your Windows computer

Install Python 3.12 if necessary. Open PowerShell in the extracted project folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Visit the localhost URL printed by Streamlit. This is a local preview, not your
submission link. Test a city, Night-only, one week, each group and no selections.
Confirm the answer table and PDF agree. Stop the preview with Ctrl+C.

## 3. Upload reviewed work to your existing public repository

Use your `Abhinav7678` account. This development session cannot push to that account.
Either use GitHub Desktop (recommended for keeping the full directory structure)
or GitHub's **Add file > Upload files**:

1. Open the extracted folder and upload its contents, not a wrapper folder.
2. Preserve `src/`, `analysis/`, `data/processed/`, `report/`, `tests/` and
   `.streamlit/`. Put `app.py` and `requirements.txt` at the repository root.
3. Never upload `.venv/`, credentials, raw data you cannot redistribute, caches or `.git/`.
4. Use a truthful commit message such as `Add reviewed analysis and dashboard baseline`.
5. Verify the folder structure and file sizes in GitHub.

You may upload a reviewed baseline at once. Do not backdate commits or delay
already-completed files to fake progress. Use subsequent days for actual
corrections, deployment, usability improvements and documentation, committed when done.

## 4. Deploy the Streamlit app

Open Streamlit Community Cloud in your browser and sign in using the GitHub
account that owns the repository. Create an app from:

- Repository: your `zippto-night-owl`
- Branch: `main`
- Entrypoint: `app.py`
- Python: 3.12 in advanced settings, when available

Wait for installation/startup, examine any build error rather than ignoring it,
and save the actual public app URL. Keep the app public and available through
31 January as required. Add its URL to the README.

## 5. Publish the report link

Open `report/Zippto_Night_Owl_Report.pdf` in the public repository.
Its GitHub file URL can be your report link. Check in an incognito window that
it opens or downloads without login. The first page is the CFO memo.

## 6. Submission gate

Do not submit until every item is true:

- Repository is public, created after unlock, with executable SQL and run instructions.
- Dashboard is reachable publicly without login, not localhost.
- Required metrics, all four filters and drill-down work on the hosted app.
- Data quality, economics, answers, experiment, memo and AI judgment are accessible.
- Night forecast shows four future study weeks, backtests and uncertainty assumptions.
- Ask the Data runs Q6 correctly and rejects an unsupported question without guessing.
- Report is public, has all answers/queries, and the CFO memo is one page.
- SQL, displayed numbers and report agree under the documented accounting scenario.
- You can explain the code, cleaning and experiment uncertainty.
- Commit history describes actual work. No fabricated dates or claims.

The supplied pages conflict between 26 and 27 December deadlines. Confirm with
the organiser and target the earlier date until clarified. Links lock on submission.

## Suggested three-line description (only use after deployment)

I analysed Zippto's late-night delivery economics and randomized free-delivery offer.
Python and DuckDB power an interactive Streamlit dashboard, auditable SQL answers and a CFO report.
Next I would validate longer-term retention and test targeted offers against a contribution-per-user guardrail.

## Walkthrough preparation

Explain these without reading a script:

- Why 3,702 duplicate rows are not the same as 1,133 exact duplicates.
- Why converting UTC before classifying night matters.
- How `-R` refund events link to original orders.
- Why every enabled store-night costs money, even without orders.
- Why experiment denominators include non-purchasers.
- Why full-cost margin and incremental variable contribution answer different questions.
- Why the observed novelty pattern does not prove long-term habits are absent.
- What AI got wrong and how you corrected it.
- Why the forecast uses only eight weeks and cannot forecast a change in fee policy.
- Why Ask the Data is a predefined-query chat, not an open-ended AI model.
