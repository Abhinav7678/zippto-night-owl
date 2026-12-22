# AI judgment

## Where AI helped
AI assisted with profiling, Python and SQL drafts, the Streamlit interface,
statistical implementation, and report structure. This is AI-assisted work:
the submitter must review, run, and understand it before submission.

## Checks implemented
The rebuild validates dimension keys, timestamp sources, normalized duplicate
consistency, refund identity/sign/chronology, delivered durations and experiment
coverage. Automated tests compare all 12 SQL outputs with independent pandas
calculations, exercise time boundaries and empty-store-night costs, and run
Streamlit with changed and empty filter selections. These checks do not certify
the organiser's answer key or prove the business assumptions.

## Where AI was wrong
An early response called the project "complete and validated" after only four
count checks and a page-load test. That was not sufficient: most filters had not
been exercised, full SQL-result reconciliation was absent, and the site was not
publicly deployed. The revised build adds focused checks and explicitly separates
local validation from public deployment.

An early interpretation also claimed fading weekly lift established novelty
rather than durable habit. The final analysis says it is consistent with novelty;
eight weeks cannot conclusively establish long-term behaviour.

## What must still be checked by the submitter
Review the refund-accounting scenarios, understand the denominator and inference
unit, check the deployed links without login, and describe only work personally
reviewed. Keep an honest record of any further corrections. No AI answer should
be treated as the organiser's answer key.
