import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.build_analysis import parse_created_at_ist, validate_delivered_orders
from src.economics import summarize
from src.sql_answers import execute_answers

DATA = Path("data/processed")


def test_ist_window_and_launch_boundaries():
    stamps = pd.Series(["2026-09-27T18:29:59Z","2026-09-27T18:30:00Z",
                        "2026-09-27T22:29:59Z","2026-09-27T22:30:00Z",
                        "2026-09-28 00:00:00"])
    parsed, utc = parse_created_at_ist(stamps)
    assert utc.tolist() == [True,True,True,True,False]
    assert parsed.dt.hour.lt(4).tolist() == [False,True,True,False,True]
    assert parsed.ge("2026-09-28").tolist() == [False,True,True,True,True]
    assert parsed.iloc[1] == parsed.iloc[4]


def test_empty_night_cost_survives_and_no_orders_is_undefined():
    orders = pd.read_parquet(DATA/"orders_analysis.parquet").iloc[:0]
    ledger = pd.read_parquet(DATA/"store_night_ledger.parquet").iloc[:1].copy()
    ledger["orders"] = 0
    result = summarize(orders,ledger,["city","hour_band"])
    assert result.contribution_margin.iloc[0] == -2300
    assert pd.isna(result.margin_per_order.iloc[0])
    half = summarize(orders,ledger,["city"],group_share=.5)
    assert half.contribution_margin.iloc[0] == -1150


def test_all_twelve_sql_answers_against_independent_calculations():
    results = {a["question_number"]:pd.DataFrame(a["result"]) for a in execute_answers(DATA)}
    all_orders = pd.read_parquet(DATA/"orders_analysis.parquet")
    post = all_orders.loc[all_orders.since_launch]
    night = post.loc[post.is_night]
    ledger = pd.read_parquet(DATA/"store_night_ledger.parquet")
    assert len(results) == 12
    assert results[1].delivered_orders.iloc[0] == len(all_orders)
    expected = post.groupby("city").net_gmv.sum().sort_values(ascending=False)
    assert results[2].city.tolist() == expected.index.tolist()
    np.testing.assert_allclose(results[2].net_gmv,expected.round(2),atol=.001)
    assert results[2].city_rank.tolist() == [1,2,3,4]
    assert results[3].night_orders.iloc[0] == len(night)
    assert results[3].total_orders.iloc[0] == len(post)
    assert results[3].night_share_pct.iloc[0] == round(100*len(night)/len(post),2)
    for band, frame in post.groupby("hour_band"):
        def value(q, column):
            return results[q].set_index("hour_band").loc[band,column]
        assert value(4,"average_order_value") == round(frame.gmv.mean(),2)
        assert value(5,"on_time_pct") == round(100*frame.on_time.mean(),2)
        cost = ledger.store_cost.sum() if band == "Night" else 0
        cm = (frame.variable_cm.sum()-cost)/len(frame)
        assert value(6,"contribution_margin_per_order") == round(cm,2)
        assert value(9,"refund_rate_pct") == round(-100*frame.refund_gmv.sum()/frame.gmv.sum(),2)
    cm_city = (night.groupby("city").variable_cm.sum()-ledger.groupby("city").store_cost.sum())/night.groupby("city").size()
    assert results[7].city.iloc[0] == cm_city.idxmin()
    assert results[7].margin_per_night_order.iloc[0] == round(cm_city.min(),2)
    customer_counts = night.groupby("customer_id").size()
    assert results[8].repeat_rate_pct.iloc[0] == round(100*customer_counts.ge(2).mean(),2)
    assert results[8].night_customers.iloc[0] == len(customer_counts)
    assert results[8].repeat_customers.iloc[0] == customer_counts.ge(2).sum()
    metrics = json.loads((DATA/"metrics.json").read_text())
    assert results[10].duplicate_rows_removed.iloc[0] == metrics["duplicate_rows_removed"]
    assert results[11].raw_utc_rows.iloc[0] == metrics["utc_rows"]
    assignments = pd.read_parquet(DATA/"experiment_assignment.parquet")
    rate = night.groupby("experiment_group").size()/assignments.groupby("experiment_group").size()
    for row in results[12].itertuples():
        assert row.orders_per_assigned_user == round(rate[row.experiment_group],4)
        assert row.assigned_users == assignments.experiment_group.eq(row.experiment_group).sum()
        assert row.night_orders == night.experiment_group.eq(row.experiment_group).sum()
    assert results[12].set_index("experiment_group").loc["free_delivery","lift_vs_control_pct"] == round(100*(rate.free_delivery/rate.control-1),2)


def test_accounting_reconciles_across_groups():
    orders = pd.read_parquet(DATA/"orders_analysis.parquet").query("since_launch")
    ledger = pd.read_parquet(DATA/"store_night_ledger.parquet")
    assert orders.night_store_cost.sum() == pytest.approx(ledger.store_cost.sum())
    np.testing.assert_allclose(
        orders.contribution_margin,
        .22*(orders.gmv-orders.discount)+orders.delivery_fee
        - orders.rider_cost-orders.packaging_cost-orders.night_store_cost)
    assert summarize(orders,ledger,["city"]).contribution_margin.sum() == pytest.approx(orders.contribution_margin.sum())


def test_app_filters_and_empty_selections():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(Path("app.py").resolve()).run(timeout=90)
    assert not app.exception
    assert app.metric[0].value == "173,726"
    assert app.metric[1].value == "INR 97.0M"
    for index, selection in [(0,["Hyderabad"]), (1,["Night"]), (2,[1]), (3,["control"])]:
        app.multiselect[index].set_value(selection).run(timeout=90)
        assert not app.exception
    orders = pd.read_parquet(DATA/"orders_analysis.parquet")
    expected = orders.query("since_launch and city == 'Hyderabad' and is_night and launch_week == 1 and experiment_group == 'control'")
    assert app.metric[0].value == f"{len(expected):,}"
    assert app.metric[3].value == f"INR {expected.contribution_margin.mean():,.2f}"
    app.multiselect[1].set_value(["Day"]).run(timeout=90)
    assert not app.exception
    assert app.metric[4].value == "N/A"
    app.multiselect[0].set_value([]).run(timeout=90)
    assert not app.exception
    assert app.metric[0].value == "0"
    assert app.metric[3].value == "N/A"


@pytest.mark.parametrize("column", [
    "gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes",
])
def test_missing_required_delivered_values_are_rejected(column):
    frame = pd.DataFrame([{
        "gmv": 100.0, "discount": 0.0, "delivery_fee": 25.0,
        "promised_minutes": 10.0, "delivered_minutes": 9.0,
    }])
    frame.loc[0, column] = np.nan
    with pytest.raises(ValueError, match="Missing required delivered-order values"):
        validate_delivered_orders(frame)
