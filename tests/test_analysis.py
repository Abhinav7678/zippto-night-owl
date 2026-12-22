from pathlib import Path

import pandas as pd


PROCESSED = Path("data/processed")


def test_headline_answers() -> None:
    orders = pd.read_parquet(PROCESSED / "orders_analysis.parquet")
    assert len(orders) == 316_981
    post = orders.loc[orders["since_launch"]]
    assert len(post) == 173_726
    assert int(post["is_night"].sum()) == 29_343


def test_complete_store_night_ledger() -> None:
    ledger = pd.read_parquet(PROCESSED / "store_night_ledger.parquet")
    assert len(ledger) == 896
    assert ledger["store_cost"].sum() == 2_060_800


def test_refunds_are_negative_and_linked() -> None:
    orders = pd.read_parquet(PROCESSED / "orders_analysis.parquet")
    assert (orders["refund_gmv"] <= 0).all()
    assert int((orders["refund_gmv"] < 0).sum()) == 10_005


def test_experiment_denominator_includes_all_assigned_users() -> None:
    assignments = pd.read_parquet(PROCESSED / "experiment_assignment.parquet")
    assert len(assignments) == 42_000
    assert assignments["customer_id"].nunique() == 42_000
