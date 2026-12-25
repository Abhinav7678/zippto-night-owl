# AI judgment

## Where AI helped
AI assisted with profiling, Python and SQL drafts, the Streamlit interface,
statistical implementation, report structure, forecast comparison and the
approved-query chat. The chat itself is deterministic, not an AI model.
This is AI-assisted work:
the submitter must review, run, and understand it before submission.

## Checks implemented
The rebuild validates dimension keys, timestamp sources, normalized duplicate
consistency, refund identity/sign/chronology, delivered durations and experiment
coverage. Automated tests compare all 12 SQL outputs with independent pandas
calculations, exercise time boundaries and empty-store-night costs, and run
Streamlit with changed and empty filter selections. The submitter also ran the
tests locally, reviewed the dashboard tabs and filters, downloaded the PDF, and
verified public access in a fresh incognito session without signing in. These
checks do not certify the organiser's answer key or prove the business assumptions.

Bonus verification checks the forecast's chronological train/test boundaries,
prediction-interval arithmetic, zero-order weeks, and agreement of every approved
chat question with its original SQL. Unsupported chat requests are tested to
ensure they run no query. The baseline is retained when the recent-mean candidate
does not improve backtest MAE; complexity is not presented as better forecasting.
The new bonus tabs still need the submitter's hosted-app check after upload.

## Where AI was wrong
An early response called the project "complete and validated" after only four
count checks and a page-load test. That was not sufficient: most filters had not
been exercised, full SQL-result reconciliation was absent, and the site was not
publicly deployed. The revised build adds focused checks and explicitly separates
local validation from public deployment.

An early interpretation also claimed fading weekly lift established novelty
rather than durable habit. The final analysis says it is consistent with novelty;
eight weeks cannot conclusively establish long-term behaviour.

An additional adversarial review found that the first headline margin convention
did not follow the cost-sheet formula literally, missing required numeric values
were not rejected explicitly, and two exports could omit a synthetic empty
store-night cost. Those issues were corrected and retested before submission.

## Verification boundary
The supplied cost sheet still leaves the economic treatment of refunds ambiguous.
The literal formula is therefore the headline result and refund alternatives are
shown as sensitivities. No AI answer or local test should be treated as the
organiser's undisclosed answer key.
