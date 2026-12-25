"""Generate the PDF and one-page memo from the same outputs as the dashboard."""
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle, KeepTogether

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed"
OUT = ROOT / "report"
styles = getSampleStyleSheet()
styles.add(ParagraphStyle("Cell", fontName="Helvetica", fontSize=7, leading=9))
styles.add(ParagraphStyle("SQL", fontName="Courier", fontSize=6, leading=8))
story = []


def read(name):
    return pd.read_csv(DATA / f"{name}.csv")


def paragraph(text, style="BodyText"):
    story.append(Paragraph(escape(text), styles[style]))
    story.append(Spacer(1, 5))


def heading(text):
    paragraph(text, "Heading1")


def tabulate(frame):
    rows = [[Paragraph(escape(str(c)), styles["Cell"]) for c in frame.columns]]
    for row in frame.itertuples(index=False, name=None):
        cells = []
        for value in row:
            text = (f"{value:,.4g}" if isinstance(value, float) else str(value))
            cells.append(Paragraph(escape(text), styles["Cell"]))
        rows.append(cells)
    table = Table(rows, colWidths=[495/len(frame.columns)]*len(frame.columns), repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#DDD6FE")),
        ("GRID", (0,0), (-1,-1), .2, colors.lightgrey),
        ("VALIGN", (0,0), (-1,-1), "TOP"),
        ("TOPPADDING", (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
    ]))
    story.extend([table, Spacer(1, 10)])


bands = read("band_summary").set_index("hour_band")
exp = read("experiment_summary").set_index("experiment_group")
tests = read("experiment_tests").set_index("metric")
weekly = read("experiment_weekly")
lift = 100*(exp.loc["free_delivery","orders_per_assigned_user"]/
            exp.loc["control","orders_per_assigned_user"]-1)
memo = f"""# CFO memo: Zippto Night Owl

## Decision
Do not scale the blanket free-delivery waiver. Retain a targeted, paid-delivery
night pilot while testing store utilisation and minimum baskets. This is a
recommendation from eight weeks of data, not a measured result of a new policy.

## Three pieces of evidence
1. Fully allocated night contribution is INR {bands.loc['Night','margin_per_order']:.2f}/order,
versus INR {bands.loc['Day','margin_per_order']:.2f} for day orders. Night loss totals
INR {-bands.loc['Night','contribution_margin']:,.2f}. All 896 enabled store-nights are charged.
2. The waiver increases orders per assigned user by {lift:.2f}%, but reduces variable
contribution per assigned user by INR {-tests.loc['night_variable_cm','free_minus_control']:.2f}
(95% CI {tests.loc['night_variable_cm','ci_95_low']:.2f} to
{tests.loc['night_variable_cm','ci_95_high']:.2f} for treatment minus control).
This excludes arbitrary shared fixed-cost allocation.
3. Weekly frequency lift falls from {weekly.iloc[0].lift_pct:.1f}% to
{weekly.iloc[-1].lift_pct:.2f}%. Conversion and AOV differences are inconclusive.
The decline is consistent with novelty, not proof that habits cannot form.

## Action and risks
Test a minimum basket or targeted offer against paid delivery with contribution
per assigned user as the economic guardrail and on-time service as a safety
metric. Higher volume can improve fixed-cost utilisation; do not equate allocated
loss with the avoidable cost of shutting down.

The supplied formula is used for the headline result; refund treatment remains
ambiguous and nights are negative under all three reported scenarios. Fixed store costs may be unavoidable
short term, shared capacity may create interference, and eight weeks do not
establish long-term retention. Corporate overhead is outside this contribution
measure. This is not a recommendation to close every night operation immediately.
"""
(OUT / "memo.md").write_text(memo)
for section in memo.split("\n\n"):
    if section.startswith("# "):
        heading(section[2:])
    elif section.startswith("## "):
        title, _, body = section.partition("\n")
        paragraph(title[3:], "Heading2")
        for item in re.split(r"\n(?=\d+\.)", body):
            paragraph(" ".join(item.splitlines()))
    else:
        paragraph(" ".join(section.splitlines()))
story.append(PageBreak())

heading("Methodology and definitions")
paragraph("Study: 3 August–22 November 2026. Since launch: 28 September 00:00 IST. "
          "Night: 00:00 inclusive to 04:00 exclusive IST. Business metrics use deduplicated, "
          "non-test delivered orders. Refunds are attributed to original order cohorts, not "
          "refund timestamps. Q1 covers all 16 weeks; Q10 and Q11 describe raw-event audits.")
heading("M1. Data quality")
tabulate(read("cleaning_flow"))
tabulate(read("quality_audit"))
paragraph("Issue counts overlap. All 3,702 repeated IDs agree after normalization; exact "
          "duplicates are only a subset. City spellings map to store city. Refund -R IDs "
          "link to original orders with sign, identity and chronology checks. Discounts "
          "above GMV are retained as observed rather than silently capped. Missing promo "
          "codes mean no code; non-delivered records have no delivered duration.")

heading("M2. Unit economics")
paragraph("Primary net revenue follows the supplied cost sheet exactly: 0.22 × "
          "(GMV - discount) + delivery fee. Contribution = net revenue - hourly rider "
          "cost - INR 7 packaging - store cost. The note does not specify the economic "
          "treatment of refunds, so the sensitivity table exposes alternatives. There "
          "is no access to the organiser's answer key.")
paragraph("Build a calendar of 16 enabled stores × 56 nights, each at INR 2,300, including "
          "zero-order nights. For occupied nights, allocate equally to their orders before "
          "filtering. Empty nights remain costs in selected city/store/week summaries. "
          "When filtering experiment groups, empty-night costs use assigned-user shares. "
          "Group allocation is descriptive, not a causal expansion forecast.")
tabulate(bands.reset_index()[["hour_band","orders","gmv","refunds","discount","delivery_fee"]])
tabulate(bands.reset_index()[["hour_band","net_revenue","rider_cost","packaging","store_cost","margin_per_order"]])
orders = pd.read_parquet(DATA/"orders_analysis.parquet")
ledger = pd.read_parquet(DATA/"store_night_ledger.parquet")
import sys
sys.path.insert(0, str(ROOT))
from src.economics import summarize
tabulate(summarize(orders.loc[orders.since_launch], ledger, ["city","hour_band"])[
    ["city","hour_band","orders","net_revenue","store_cost","margin_per_order"]])
tabulate(read("refund_sensitivity"))

heading("M4. Randomized experiment")
paragraph("Intention-to-treat uses all assigned users, including zero-order users. Night "
          "conversion is any delivered night order; frequency is night orders/assigned user. "
          "AOV is aggregate GMV/orders, not an average of user AOVs. Reported outcomes are "
          "not necessarily generalisable to unassigned populations.")
tabulate(read("experiment_summary")[["experiment_group","assigned_users","conversion_rate",
                                   "orders_per_assigned_user","aov","margin_per_assigned_user"]])
tabulate(read("experiment_checks"))
tabulate(read("baseline_balance"))
tabulate(read("treatment_compliance"))
paragraph("Absence of a significant balance test does not prove randomisation. "
          "Baseline SMDs assess practical imbalance. Tests are exploratory and unadjusted "
          "for multiple comparisons. Welch intervals use the user as the independent unit. "
          "AOV uses a user-clustered ratio delta method. Shared capacity can violate "
          "no-interference assumptions. Allocated margin CIs condition on observed store "
          "cost shares; variable contribution is the cleaner treatment-economics metric.")
tabulate(read("experiment_tests").drop(columns="method"))
paragraph("Frequency increases and variable contribution decreases; conversion and AOV "
          "intervals include zero. Significance does not imply commercial value.")
tabulate(read("experiment_weekly"))
tabulate(read("novelty_test"))
paragraph("The novelty contrast compares average weekly orders in weeks 7–8 versus "
          "weeks 1–2 within each user, then compares that change between groups. This "
          "exploratory contrast was selected after seeing the pattern; it is not preregistered.")

heading("Bonus. Daytime demand")
tabulate(read("daytime_bonus"))
tabulate(read("experiment_extra"))
paragraph("Customers observed ordering at night are self-selected. Their daytime orders "
          "cannot establish a causal habit effect. The randomized daytime orders/user "
          "contrast is reported in the test table: its interval includes zero.")

story.append(PageBreak())
heading("Bonus. Four-week night-demand forecast")
forecast_meta = json.loads((DATA / "forecast_metadata.json").read_text())
paragraph(f"As of {forecast_meta['as_of']}. All four cities combined; delivered night "
          f"orders only. Selected method: {forecast_meta['selected_method']}. "
          f"Four-week point total: {forecast_meta['four_week_point_total']:,.0f} orders. "
          "This forecasts the four weeks after the study ends, not after the submission date.")
tabulate(read("forecast_weekly")[[
    "week_start", "week_end", "forecast_orders", "lower_80", "upper_80", "lower_95", "upper_95"]])
paragraph("Backtest: train on weeks 1-4 and predict week 5; advance the training cutoff "
          "one week at a time through week 7. The baseline predicts the last observed "
          "week; the alternative predicts the latest four-week mean. Every forecast uses "
          "only observations available at its origin. Also evaluate horizons 2-4 where "
          "actuals exist. " + forecast_meta["selection"])
tabulate(read("forecast_scores")[["method", "horizon", "folds", "mae_orders", "rmse_orders", "wape_pct"]])
paragraph("MAE and RMSE are orders/week; WAPE is a percentage. Detailed predictions, "
          "training cutoffs, actuals and interval coverage are in forecast_backtest.csv "
          "and the dashboard. This is a small retrospective validation, not independent "
          "proof that the selected model will generalise.")
paragraph(forecast_meta["interval_method"])
paragraph(forecast_meta["limitations"])
paragraph(forecast_meta["total_warning"])

story.append(PageBreak())
heading("Bonus. Ask the Data")
paragraph("A deterministic chat interface runs the same 12 approved queries from "
          "analysis/answers.sql. Select a predefined question, type Q1-Q12 or its exact "
          "wording. Each answer shows its result table, scope, source and executed SQL. "
          "Example: Q6 returns Day INR 97.17 and Night INR -21.52 per order. User input "
          "selects an allowlisted question; it never becomes SQL or a system command. "
          "Unsupported wording, custom filters and instructions are explicitly rejected. "
          "No external model or API key is used; this is not an open-ended LLM chatbot. "
          "Sidebar filters do not apply. The last 10 messages remain only in session state.")

heading("M3. Answer table with executable queries")
paragraph("SQL setup and complete queries: analysis/answers.sql. Tables are built from "
          "the processed Parquet outputs. Each answer below includes the exact query and "
          "its machine-readable result. Automated tests reconcile all twelve with separate "
          "pandas calculations, not an external answer key.")
for row in read("answers").itertuples():
    table = Table([
        [Paragraph(f"Q{row.question_number}", styles["Cell"]),
         Paragraph(escape(row.question), styles["BodyText"])],
        [Paragraph("Answer", styles["Cell"]),
         Paragraph(escape(row.answer), styles["BodyText"])],
        [Paragraph("SQL", styles["Cell"]),
         Paragraph(escape(row.sql).replace("\n","<br/>").replace(" ","&nbsp;"), styles["SQL"])],
    ], colWidths=[40,455])
    table.setStyle(TableStyle([
        ("VALIGN",(0,0),(-1,-1),"TOP"), ("GRID",(0,0),(-1,-1),.2,colors.lightgrey),
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#DDD6FE")),
    ]))
    story.extend([KeepTogether(table),Spacer(1,12)])

heading("M5. Dashboard and delivery")
paragraph("The Streamlit application contains all six metrics, city/hour-band/week/group "
          "filters, store and order drill-down, CSV downloads and the report. Filters "
          "affect Overview and Unit economics. Experiment and required answers intentionally "
          "remain study-wide. No-order rates are N/A, never a fabricated 0%. The app is "
          "hosted on Streamlit Community Cloud and was verified in a fresh incognito "
          "session without signing in.")
paragraph("New bonus tabs are Night forecast and Ask the Data. After publishing this "
          "revision, verify both tabs and their downloads on the hosted app without login; "
          "the earlier deployment check does not certify these new additions.")
heading("M7. AI judgment")
for block in (OUT/"ai_judgment.md").read_text().split("\n\n"):
    paragraph(" ".join(block.replace("#","").splitlines()))


def footer(canvas, doc):
    canvas.setFont("Helvetica",8)
    canvas.drawString(50,25,"Zippto Night Owl | AI-assisted analysis")
    canvas.drawRightString(545,25,f"Page {doc.page}")


document = SimpleDocTemplate(str(OUT/"Zippto_Night_Owl_Report.pdf"), pagesize=A4,
    leftMargin=50,rightMargin=50,topMargin=35,bottomMargin=40,
    title="Zippto Night Owl: economics and experiment")
document.build(story, onFirstPage=footer, onLaterPages=footer)
print(OUT/"Zippto_Night_Owl_Report.pdf")
