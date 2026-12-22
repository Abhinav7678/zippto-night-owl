"""Shared fixed-cost accounting for SQL reconciliation and dashboard filters."""
import pandas as pd


def summarize(orders, ledger, keys, group_share=1.0):
    """Include zero-order store-nights; undefined per-order values remain null.

    Pass a prefiltered ledger, or an empty ledger for day-only selections.
    Group-filtered costs use original store-night order shares; empty nights use
    the selected share of assigned users. This is accounting, not a causal effect.
    """
    result = orders.groupby(keys, dropna=False).agg(
        orders=("order_id", "size"), gmv=("gmv", "sum"),
        refunds=("refund_gmv", "sum"), discount=("discount", "sum"),
        delivery_fee=("delivery_fee", "sum"), net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost", "sum"), packaging=("packaging_cost", "sum"),
        variable_cm=("variable_cm", "sum"),
        allocated_store_cost=("night_store_cost", "sum"),
        on_time_orders=("on_time", "sum"),
    ).reset_index()
    idle = ledger.loc[ledger["orders"].eq(0)].copy()
    idle["hour_band"] = "Night"
    idle["idle_store_cost"] = idle["store_cost"] * group_share
    if len(idle):
        cost = idle.groupby(keys)["idle_store_cost"].sum().reset_index()
        result = result.merge(cost, on=keys, how="outer").fillna(0)
    else:
        result["idle_store_cost"] = 0.0
    result["store_cost"] = result["allocated_store_cost"] + result["idle_store_cost"]
    result["contribution_margin"] = result["variable_cm"] - result["store_cost"]
    denominator = result["orders"].where(result["orders"].gt(0))
    result["margin_per_order"] = result["contribution_margin"] / denominator
    result["aov"] = result["gmv"] / denominator
    result["on_time_pct"] = 100 * result["on_time_orders"] / denominator
    return result
