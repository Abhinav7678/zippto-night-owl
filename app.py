"""Public Streamlit dashboard; run with `streamlit run app.py`."""
import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.ask_data import QUESTIONS, UnsupportedQuestion, answer_question, resolve_question
from src.economics import summarize

ROOT = Path(__file__).parent
DATA = ROOT / "data/processed"
st.set_page_config(page_title="Zippto Night Owl", page_icon="🌙", layout="wide")
DATA_FILES = (
    DATA / "orders_analysis.parquet",
    DATA / "store_night_ledger.parquet",
    DATA / "experiment_assignment.parquet",
)


@st.cache_data
def load(data_version):
    return (
        pd.read_parquet(DATA_FILES[0]),
        pd.read_parquet(DATA_FILES[1]),
        pd.read_parquet(DATA_FILES[2]),
    )


def current_data_version():
    return tuple((path.name, path.stat().st_size, path.stat().st_mtime_ns) for path in DATA_FILES)


@st.cache_data
def approved_answer(number, data_version):
    return answer_question(f"Q{number}", DATA)


def csv(name):
    return pd.read_csv(DATA / f"{name}.csv")


def money(value):
    return "N/A" if pd.isna(value) else f"INR {value:,.2f}"


def compact_money(value):
    if pd.isna(value):
        return "N/A"
    if abs(value) >= 1_000_000:
        return f"INR {value / 1_000_000:,.1f}M"
    return money(value)


st.title("Zippto Night Owl")
st.caption("Delivered orders | 28 September–22 November 2026 | Night: 00:00 inclusive–04:00 exclusive IST")
orders, ledger, assignments = load(current_data_version())
post = orders.loc[orders.since_launch]
with st.sidebar:
    st.header("Explore filters")
    cities = st.multiselect("City", sorted(post.city.unique()), default=sorted(post.city.unique()))
    bands = st.multiselect("Hour band", ["Night", "Day"], default=["Night", "Day"])
    weeks = st.multiselect("Launch week", list(range(1,9)), default=list(range(1,9)))
    groups = st.multiselect("Experiment group", ["control", "free_delivery"], default=["control", "free_delivery"])
    st.caption("Filters affect Overview and Unit economics only. Other tabs show fixed study-wide results.")
    st.caption("Night repeat = customers with 2+ night orders / customers with 1+ night order within the selected period.")

filtered = post.loc[post.city.isin(cities) & post.hour_band.isin(bands)
                    & post.launch_week.isin(weeks) & post.experiment_group.isin(groups)]
selected_ledger = ledger.loc[ledger.city.isin(cities) & ledger.launch_week.isin(weeks)]
if "Night" not in bands or not groups:
    selected_ledger = selected_ledger.iloc[0:0]
group_share = assignments.experiment_group.isin(groups).mean()
summary = summarize(filtered, selected_ledger, ["hour_band"], group_share)
total_cm = summary.contribution_margin.sum()
tabs = st.tabs(["Overview", "Unit economics", "Experiment", "Data quality",
                "12 answers + SQL", "CFO memo", "AI judgment", "Daytime bonus",
                "Night forecast", "Ask the Data"])

with tabs[0]:
    count = len(filtered)
    night_counts = filtered.loc[filtered.is_night].groupby("customer_id").size()
    repeat = f"{100*night_counts.ge(2).mean():.2f}%" if len(night_counts) else "N/A"
    values = [
        ("Orders", f"{count:,}"), ("Gross GMV", compact_money(filtered.gmv.sum())),
        ("AOV", money(filtered.gmv.mean())),
        ("Margin / order", money(total_cm/count) if count else "N/A"),
        ("Night repeat rate", repeat),
        ("On-time", f"{100*filtered.on_time.mean():.2f}%" if count else "N/A"),
    ]
    for column, (label, value) in zip(st.columns(6), values):
        column.metric(label, value)
    if not count:
        st.info(f"No delivered orders selected. Contribution including selected fixed costs: {money(total_cm)}.")
    else:
        weekly = filtered.groupby(["launch_week", "hour_band"]).size().rename("orders").reset_index()
        st.plotly_chart(px.line(weekly, x="launch_week", y="orders", color="hour_band", markers=True,
                               title="Delivered orders by week"), width="stretch")
    city = summarize(filtered, selected_ledger, ["city"], group_share)
    st.dataframe(city[["city","orders","gmv","aov","contribution_margin","margin_per_order","on_time_pct"]],
                 hide_index=True, width="stretch")
    st.subheader("Store drill-down")
    stores = summarize(filtered, selected_ledger, ["city","store_id","hour_band"], group_share)
    st.dataframe(stores, hide_index=True, width="stretch")
    choices = sorted(set(filtered.store_id) | set(selected_ledger.store_id))
    store = st.selectbox("Inspect store orders", ["All selected stores"] + choices)
    detail = filtered if store == "All selected stores" else filtered.loc[filtered.store_id.eq(store)]
    st.caption("First 200 orders shown. Download contains all selected store orders.")
    st.dataframe(detail.head(200), hide_index=True)
    st.download_button("Download selected orders", detail.to_csv(index=False).encode(), "selected_orders.csv", "text/csv")

with tabs[1]:
    st.subheader("Filtered unit economics")
    st.dataframe(summary, hide_index=True, width="stretch")
    st.dataframe(summarize(filtered, selected_ledger, ["city","hour_band"], group_share),
                 hide_index=True, width="stretch")
    if len(summary):
        chart = summary.melt(id_vars="hour_band", value_vars=[
            "net_revenue","rider_cost","packaging","store_cost","contribution_margin"],
            var_name="component", value_name="INR")
        st.plotly_chart(px.bar(chart, x="hour_band", y="INR", color="component", barmode="group"),
                        width="stretch")
    st.markdown("""
**Primary formula:** net revenue = 22% × (GMV − discount) + delivery fee, exactly
as stated in the supplied cost sheet. Refund-adjusted goods margin and full-cash-loss
alternatives are shown below as sensitivities, not silently substituted.

**Fixed costs:** INR 2,300 for every enabled store-night in the calendar. Allocate
occupied nights across their actual orders before filtering. Empty nights remain
in the ledger. For a group filter, empty-night costs use that group's assigned-user
share. Group margins are accounting allocations, not causal costs of expansion.
""")
    st.subheader("Refund sensitivity — full study, not filtered")
    st.dataframe(csv("refund_sensitivity"), hide_index=True)

with tabs[2]:
    st.info("Study-wide intention-to-treat analysis. Sidebar filters intentionally do not change experimental denominators.")
    st.dataframe(csv("experiment_summary"), hide_index=True)
    st.dataframe(csv("experiment_extra"), hide_index=True)
    st.subheader("Randomisation and baseline balance")
    st.dataframe(csv("experiment_checks"), hide_index=True)
    st.dataframe(csv("baseline_balance"), hide_index=True)
    st.subheader("Observed treatment delivery")
    st.dataframe(csv("treatment_compliance"), hide_index=True)
    st.caption("p > 0.05 is absence of detected imbalance, not proof of randomisation. SMD is the standardized mean difference.")
    st.subheader("Treatment effects and uncertainty")
    st.dataframe(csv("experiment_tests"), hide_index=True)
    st.markdown("""
Effects are free-delivery minus control, using all 42,000 assigned users.
`converted` is a probability difference (multiply by 100 for percentage points).
`night_orders` is orders/user; `night_variable_cm` and `night_cm` are INR/user.
`aov` is INR/order. Welch intervals/tests operate at the user level.
AOV uses a user-clustered ratio delta method, not an order-level independent t-test.

**Interpretation:** frequency increases; conversion and AOV do not show clear
changes at 5%. Variable contribution measures the treatment's economic effect
without arbitrary shared fixed-cost allocation. Fully allocated margin is
descriptive. These exploratory intervals are unadjusted for multiple comparisons.
""")
    weekly = csv("experiment_weekly")
    weekly["error_plus"] = weekly.ci_95_high-weekly.difference
    weekly["error_minus"] = weekly.difference-weekly.ci_95_low
    st.plotly_chart(px.scatter(weekly, x="launch_week", y="difference",
        error_y="error_plus", error_y_minus="error_minus",
        title="Weekly difference in orders/user with 95% CIs").add_hline(y=0),
        width="stretch")
    st.dataframe(weekly.drop(columns=["error_plus","error_minus"]), hide_index=True)
    st.dataframe(csv("novelty_test"), hide_index=True)
    st.warning("Late-versus-early comparison uses within-user changes. Declining effects are consistent with novelty, not proof against long-term habit. Shared store capacity may cause interference between groups.")

with tabs[3]:
    st.subheader("Sequential reconciliation")
    st.dataframe(csv("cleaning_flow"), hide_index=True)
    st.subheader("Issue audit")
    st.dataframe(csv("quality_audit"), hide_index=True)
    st.caption("Issue counts overlap; do not sum them. Refunds and cancellations remain legitimate events but are not delivered-order counts.")
    st.markdown("""
UTC stamps are converted before determining launch/week/night. Duplicate IDs are
removed only after business fields and normalized timestamps agree. Refunds are
joined by stripping `-R`, with identity, sign and chronology checks. Test orders
are removed before customer joins. City comes from the store dimension.
Discounts exceeding GMV are retained as recorded, not capped without evidence.
""")
    st.json(json.loads((DATA/"metrics.json").read_text()))

with tabs[4]:
    st.info("Fixed question definitions: Q1 covers all 16 weeks; Q10/Q11 are raw-event audits; other business outcomes are post-launch.")
    answer_table = csv("answers")
    st.dataframe(answer_table[["question_number","question","answer","sql"]], hide_index=True)
    for row in answer_table.itertuples():
        with st.expander(f"Q{row.question_number}: {row.answer}"):
            st.code(row.sql, language="sql")
            st.dataframe(pd.DataFrame(json.loads(row.query_result)), hide_index=True)
    st.download_button("Download answers with queries", answer_table.to_csv(index=False).encode(),
                       "answers_with_queries.csv", "text/csv")

with tabs[5]:
    st.subheader("CFO memo — recommendation and risks")
    st.markdown((ROOT/"report/memo.md").read_text())
    st.download_button("Download full PDF report", (ROOT/"report/Zippto_Night_Owl_Report.pdf").read_bytes(),
                       "Zippto_Night_Owl_Report.pdf", "application/pdf")

with tabs[6]:
    st.markdown((ROOT/"report/ai_judgment.md").read_text())

with tabs[7]:
    st.subheader("Do night users also order during the day?")
    st.dataframe(csv("daytime_bonus"), hide_index=True)
    st.warning("Night-user status is selected after treatment. This comparison is descriptive, not evidence that ordering at night causes daytime demand.")
    st.markdown("The randomized comparison below instead measures whether assigning free delivery changes daytime orders per user.")
    st.dataframe(csv("experiment_extra")[["experiment_group","day_orders_per_user"]], hide_index=True)
    st.dataframe(csv("experiment_tests").query("metric == 'day_orders'"), hide_index=True)

with tabs[8]:
    st.subheader("Four-week night-demand forecast")
    st.info("Study-wide forecast as of 22 November 2026, not today's date. "
            "All four cities combined; sidebar filters do not apply.")
    history = csv("forecast_history")
    forecast = csv("forecast_weekly")
    scores = csv("forecast_scores")
    metadata = json.loads((DATA / "forecast_metadata.json").read_text())
    st.markdown(f"**Selected method:** {metadata['selected_method']}. "
                f"**Four-week expected total:** {metadata['four_week_point_total']:,.0f} delivered orders.")
    st.caption(metadata["selection"])
    chart = go.Figure()
    chart.add_scatter(x=history.week_start, y=history.orders, name="Observed", mode="lines+markers")
    chart.add_scatter(x=forecast.week_start, y=forecast.upper_95, name="95% upper",
                      line={"width": 0}, hoverinfo="skip", showlegend=False)
    chart.add_scatter(x=forecast.week_start, y=forecast.lower_95, name="Model-based 95% range",
                      fill="tonexty", line={"width": 0})
    chart.add_scatter(x=forecast.week_start, y=forecast.forecast_orders,
                      name="Forecast", mode="lines+markers", line={"dash": "dash"})
    chart.update_layout(xaxis_title="Week starting (IST)", yaxis_title="Delivered night orders")
    st.plotly_chart(chart, width="stretch")
    st.dataframe(forecast, hide_index=True, width="stretch")
    st.caption("Bounds are for each individual week. " + metadata["total_warning"])
    st.subheader("Chronological backtest")
    st.markdown("Train through week 4 and predict week 5, then roll forward through week 8. "
                "Compare last-week baseline with the mean of the latest four training weeks. "
                "No validation target is used in its own training window.")
    st.dataframe(scores, hide_index=True, width="stretch")
    st.caption("MAE/RMSE are orders per week; WAPE is a percentage (undefined for all-zero actuals). "
               "Coverage is observed on very few, overlapping folds, not a reliability guarantee. "
               "Longer-horizon scores are descriptive; only one-step MAE selects the method.")
    with st.expander("Training dates, predictions and actuals for every fold"):
        st.dataframe(csv("forecast_backtest"), hide_index=True)
    st.warning(metadata["limitations"])
    with st.expander("Prediction-interval assumptions"):
        st.write(metadata["interval_method"])
    st.download_button("Download four-week forecast", forecast.to_csv(index=False).encode(),
                       "night_forecast.csv", "text/csv")
    st.download_button("Download forecast backtest", csv("forecast_backtest").to_csv(index=False).encode(),
                       "night_forecast_backtest.csv", "text/csv")

with tabs[9]:
    st.subheader("Ask the Data")
    st.info("A deterministic, predefined-question chat, not a generative AI model. "
            "No external API, API key or user-written SQL. Answers are study-wide; sidebar filters do not apply.")
    st.caption("Choose one of the 12 verified questions, type Q1-Q12, or enter its exact wording. "
               "Custom questions, added filters and conversational follow-ups are explicitly rejected.")
    if "data_chat" not in st.session_state:
        st.session_state.data_chat = []
    if st.button("Clear conversation", key="clear_data_chat"):
        st.session_state.data_chat = []
    with st.form("approved_question"):
        selected_question = st.selectbox(
            "Supported questions", list(QUESTIONS), index=5,
            format_func=lambda number: f"Q{number}: {QUESTIONS[number]}", key="ask_preset")
        submitted = st.form_submit_button("Ask selected question")
    typed = st.chat_input("Type Q1-Q12 or an exact supported question", key="ask_prompt", max_chars=250)
    if submitted or typed:
        prompt = f"Q{selected_question}" if submitted else typed
        st.session_state.data_chat = (st.session_state.data_chat + [prompt])[-10:]
    query_files = (ROOT / "analysis/answers.sql", DATA / "quality_audit.csv")
    query_version = current_data_version() + tuple(
        (path.name, path.stat().st_size, path.stat().st_mtime_ns) for path in query_files)
    for prompt in st.session_state.data_chat:
        with st.chat_message("user"):
            st.text(prompt)
        with st.chat_message("assistant"):
            try:
                question_number = resolve_question(prompt)
            except UnsupportedQuestion as error:
                st.warning(str(error))
                continue
            answer = approved_answer(question_number, query_version)
            st.markdown(f"**{answer['question']}**")
            st.caption(answer["scope"])
            st.dataframe(pd.DataFrame(answer["result"]), hide_index=True, width="stretch")
            if answer["caveat"]:
                st.caption(answer["caveat"])
            with st.expander("Source and executed SQL"):
                st.caption("Source: analysis/answers.sql, executed against processed project data.")
                st.code(answer["query"], language="sql")
    st.caption("The last 10 messages are retained in this browser session; no chat transcript is saved by this app.")
