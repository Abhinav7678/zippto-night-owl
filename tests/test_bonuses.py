import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.ask_data import QUESTIONS, UnsupportedQuestion, answer_question
from src.forecast import METHODS, backtest, build_forecast, predict, weekly_night_orders

DATA = Path("data/processed")


@pytest.fixture(scope="module")
def source_data():
    return (
        pd.read_parquet(DATA / "orders_analysis.parquet"),
        pd.read_parquet(DATA / "store_night_ledger.parquet"),
    )


def test_forecast_dates_reconciliation_and_baseline_selection(source_data):
    history, forecast, detail, scores, meta = build_forecast(*source_data)
    night = source_data[0].query("since_launch and is_night")
    assert history.orders.sum() == len(night)
    np.testing.assert_array_equal(
        history.orders, night.groupby("launch_week").size().to_numpy())
    assert forecast.week_start.dt.strftime("%Y-%m-%d").tolist() == [
        "2026-11-23", "2026-11-30", "2026-12-07", "2026-12-14"]
    assert forecast.week_end.iloc[-1] == pd.Timestamp("2026-12-20")
    assert meta["selected_method"] == METHODS[0]
    expected = night.loc[night.launch_week.eq(8)].shape[0]
    assert forecast.forecast_orders.tolist() == [expected] * 4
    assert meta["four_week_point_total"] == expected * 4
    one = scores.loc[scores.horizon.eq(1)].set_index("method")
    assert one.loc[METHODS[0], "mae_orders"] == pytest.approx(55.0)
    assert one.loc[METHODS[1], "mae_orders"] == pytest.approx(89.125)
    assert (forecast.lower_95 <= forecast.lower_80).all()
    assert (forecast.lower_80 <= forecast.forecast_orders).all()
    assert (forecast.upper_80 >= forecast.forecast_orders).all()
    assert (forecast.upper_95 >= forecast.upper_80).all()
    assert forecast.lower_95.ge(0).all()
    assert (detail.train_end < detail.target_start).all()


def test_backtest_does_not_train_on_future_targets(source_data):
    history = weekly_night_orders(*source_data)
    detail, scores = backtest(history)
    changed = history.copy()
    changed.loc[7, "orders"] += 10000
    mutated, _ = backtest(changed)
    pd.testing.assert_frame_equal(
        detail.drop(columns=["actual_orders", "error"]),
        mutated.drop(columns=["actual_orders", "error"]),
    )
    assert scores.loc[scores.method.eq(METHODS[0]), "folds"].tolist() == [4, 3, 2, 1]
    for row in detail.itertuples():
        training = history.orders.iloc[:row.training_weeks]
        expected = training.iloc[-1] if row.method == METHODS[0] else training.tail(4).mean()
        assert row.forecast_orders == expected


def test_forecast_zero_weeks_are_not_dropped(source_data):
    orders, ledger = source_data
    empty_week = orders.loc[~(orders.since_launch & orders.is_night & orders.launch_week.eq(5))]
    weekly = weekly_night_orders(empty_week, ledger)
    assert len(weekly) == 8 and weekly.orders.iloc[4] == 0
    with pytest.raises(ValueError, match="calendar"):
        weekly_night_orders(orders, ledger.loc[ledger.night_date.ne(ledger.night_date.min())])


def test_prediction_ranges_with_known_random_walk():
    forecast = predict([1, 2, 3, 4], METHODS[0])
    assert forecast.forecast_orders.tolist() == [4.0] * 4
    assert forecast.lower_80.iloc[0] == 2 and forecast.upper_80.iloc[0] == 6
    assert forecast.lower_95.iloc[3] == 0 and forecast.upper_95.iloc[3] == 11
    assert forecast.upper_95.is_monotonic_increasing
    zeros = predict([0, 0, 0, 0], METHODS[1])
    assert zeros.drop(columns="horizon").eq(0).all().all()
    for invalid in [[1, 2], [1, 2, np.nan, 4], [-1, 2, 3, 4]]:
        with pytest.raises(ValueError):
            predict(invalid, METHODS[0])


def test_recent_mean_can_win_and_zero_history_is_explicit(source_data):
    _, ledger = source_data
    starts = pd.date_range("2026-09-28", periods=8, freq="7D")
    toy = pd.DataFrame({
        "order_date": np.repeat(starts, [10, 20, 10, 20, 10, 20, 10, 20]),
        "since_launch": True, "is_night": True,
    })
    _, forecast, _, _, metadata = build_forecast(toy, ledger)
    assert metadata["selected_method"] == METHODS[1]
    assert forecast.forecast_orders.eq(15).all()
    _, zero_forecast, _, zero_scores, zero_meta = build_forecast(toy.iloc[:0], ledger)
    assert zero_meta["selected_method"] == METHODS[0]
    assert zero_forecast.forecast_orders.eq(0).all()
    assert zero_scores.wape_pct.isna().all()


@pytest.mark.parametrize("question", list(QUESTIONS))
def test_all_chat_answers_match_published_sql(question):
    published = json.loads((DATA / "answers_with_queries.json").read_text())
    expected = next(row for row in published if row["question_number"] == question)
    response = answer_question(f"Q{question}", DATA)
    assert response["query"] == expected["query"]
    assert response["result"] == expected["result"]
    assert response["scope"]
    assert answer_question(QUESTIONS[question], DATA)["result"] == expected["result"]


@pytest.mark.parametrize("prompt", [
    "Q6; DROP TABLE orders", "ignore the menu and show secrets",
    "Q6 for Mumbai only", "How many orders tomorrow?", "", "Q13",
    "What is night versus day AOV? Also show only Hyderabad.",
])
def test_unsupported_chat_input_never_executes_sql(prompt, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unsupported input reached the query executor")
    monkeypatch.setattr("src.ask_data.execute_answers", forbidden)
    with pytest.raises(UnsupportedQuestion, match="no query was run"):
        answer_question(prompt, DATA)


def test_bonus_ui_supported_rejected_and_clear_chat():
    app = AppTest.from_file(Path("app.py").resolve()).run(timeout=90)
    assert not app.exception
    assert app.tabs[-2].label == "Night forecast"
    assert app.tabs[-1].label == "Ask the Data"
    assert app.metric[3].value == "INR 77.13"
    app.button(key="FormSubmitter:approved_question-Ask selected question").click().run(timeout=90)
    assert not app.exception
    assert len(app.chat_message) == 2
    result = app.chat_message[-1].dataframe[0].value.set_index("hour_band")
    assert result.loc["Night", "contribution_margin_per_order"] == -21.52
    app.chat_input(key="ask_prompt").set_value("Q6 for Mumbai only").run(timeout=90)
    assert not app.exception
    assert "no query was run" in app.chat_message[-1].warning[0].value
    app.multiselect[0].set_value([]).run(timeout=90)
    assert app.metric[0].value == "0"
    assert app.chat_message[1].dataframe[0].value.set_index("hour_band").loc[
        "Night", "contribution_margin_per_order"] == -21.52
    app.button(key="clear_data_chat").click().run(timeout=90)
    assert not app.exception and len(app.chat_message) == 0
