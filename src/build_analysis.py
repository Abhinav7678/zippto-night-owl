from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import chisquare, chi2_contingency


LAUNCH = pd.Timestamp("2026-09-28 00:00:00")
STUDY_START = pd.Timestamp("2026-08-03 00:00:00")
GOODS_MARGIN = 0.22
PACKAGING_COST = 7.0
STORE_NIGHT_COST = 2300.0


def validate_delivered_orders(delivered: pd.DataFrame) -> None:
    required = [
        "gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"
    ]
    missing = delivered[required].isna().sum()
    if missing.any():
        details = ", ".join(f"{column}={count}" for column, count in missing[missing.gt(0)].items())
        raise ValueError(f"Missing required delivered-order values: {details}")
    if delivered.gmv.le(0).any():
        raise ValueError("Delivered GMV must be positive")
    if delivered.delivered_minutes.lt(0).any() or delivered.promised_minutes.le(0).any():
        raise ValueError("Invalid delivery timing")


def parse_created_at_ist(created_at: pd.Series) -> tuple[pd.Series, pd.Series]:
    is_utc = created_at.astype(str).str.endswith("Z")
    parsed = pd.Series(pd.NaT, index=created_at.index, dtype="datetime64[ns]")
    parsed.loc[is_utc] = (
        pd.to_datetime(created_at.loc[is_utc], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    parsed.loc[~is_utc] = pd.to_datetime(created_at.loc[~is_utc])
    return parsed, is_utc


def build_analysis(input_dir: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    orders_raw = pd.read_csv(input_dir / "orders.csv")
    exact_duplicates = int(orders_raw.duplicated().sum())
    customers = pd.read_csv(input_dir / "customers.csv")
    assignments = pd.read_csv(input_dir / "experiment_assignment.csv")
    stores = pd.read_csv(input_dir / "stores.csv")
    riders = pd.read_csv(input_dir / "riders.csv")
    rider_costs = pd.read_csv(input_dir / "cost_rider_by_hour.csv")
    with (input_dir / "cost_sheet.json").open(encoding="utf-8") as file:
        cost_sheet = json.load(file)
    for name, frame, key in [
        ("customers", customers, "customer_id"),
        ("assignments", assignments, "customer_id"),
        ("stores", stores, "store_id"), ("riders", riders, "rider_id"),
    ]:
        if frame[key].isna().any() or frame[key].duplicated().any():
            raise ValueError(f"Missing or duplicate primary key in {name}")
    if set(assignments.customer_id) != set(customers.customer_id):
        raise ValueError("Assignment population differs from customer population")
    if set(assignments.experiment_group) != {"control", "free_delivery"}:
        raise ValueError("Unexpected experiment groups")
    if not pd.to_datetime(assignments.assigned_at).eq(LAUNCH).all():
        raise ValueError("Assignment date differs from launch; exposure needs review")
    if not set(orders_raw.status).issubset({"DELIVERED", "CANCELLED", "REFUNDED"}):
        raise ValueError("Unknown order status")
    if not orders_raw.source_system.isin(["app", "legacy_pos"]).all():
        raise ValueError("Unknown timestamp source")

    expected_costs = {
        "gross_margin_on_goods": GOODS_MARGIN,
        "packaging_cost_per_order": PACKAGING_COST,
        "night_store_cost_per_store_per_night_inr": STORE_NIGHT_COST,
    }
    for key, expected in expected_costs.items():
        if float(cost_sheet[key]) != expected:
            raise ValueError(f"Unexpected {key}: {cost_sheet[key]}")

    canonical_city = stores.set_index("store_id")["city"]
    orders_raw["created_at_ist"], utc_mask = parse_created_at_ist(
        orders_raw["created_at"]
    )
    if not utc_mask.eq(orders_raw.source_system.eq("legacy_pos")).all():
        raise ValueError("Source system and timezone stamp disagree")
    if orders_raw.created_at_ist.isna().any():
        raise ValueError("Missing order timestamp")
    orders_raw["canonical_city"] = orders_raw["store_id"].map(canonical_city)

    if orders_raw["canonical_city"].isna().any():
        raise ValueError("Some orders reference an unknown store.")

    duplicate_rows = len(orders_raw) - orders_raw["order_id"].nunique()
    duplicate_groups = orders_raw.loc[
        orders_raw.duplicated("order_id", keep=False)
    ].copy()
    substantive_columns = [
        "customer_id",
        "store_id",
        "rider_id",
        "status",
        "gmv",
        "discount",
        "delivery_fee",
        "promo_code",
        "promised_minutes",
        "delivered_minutes",
        "is_test",
        "created_at_ist",
        "canonical_city",
    ]
    conflicts = {
        column: int(
            (
                duplicate_groups.groupby("order_id")[column].nunique(dropna=False)
                > 1
            ).sum()
        )
        for column in substantive_columns
    }
    if any(conflicts.values()):
        raise ValueError(f"Conflicting duplicate order records found: {conflicts}")

    orders_raw["source_rank"] = orders_raw["source_system"].map(
        {"app": 0, "legacy_pos": 1}
    )
    deduplicated = (
        orders_raw.sort_values(["order_id", "source_rank"])
        .drop_duplicates("order_id", keep="first")
        .copy()
    )
    test_rows_removed = int(deduplicated["is_test"].sum())
    clean_rows = deduplicated.loc[~deduplicated["is_test"]].copy()
    clean_rows["city"] = clean_rows["canonical_city"]
    if not clean_rows.customer_id.isin(customers.customer_id).all():
        raise ValueError("Unknown non-test customer")
    if not clean_rows.rider_id.isin(riders.rider_id).all():
        raise ValueError("Unknown rider")

    refunds = clean_rows.loc[clean_rows["status"].eq("REFUNDED")].copy()
    refunds["base_order_id"] = refunds["order_id"].str.removesuffix("-R")
    delivered = clean_rows.loc[clean_rows["status"].eq("DELIVERED")].copy()
    missing_refund_links = ~refunds["base_order_id"].isin(delivered["order_id"])
    if missing_refund_links.any():
        raise ValueError("At least one refund does not link to a delivered order.")
    if not refunds.order_id.str.endswith("-R").all() or not refunds.gmv.lt(0).all():
        raise ValueError("Invalid refund identifier or sign")
    validate_delivered_orders(delivered)
    linked = refunds.merge(
        delivered[["order_id", "customer_id", "store_id", "created_at_ist"]],
        left_on="base_order_id", right_on="order_id", suffixes=("_refund", "_order"),
        validate="many_to_one",
    )
    if (
        linked.customer_id_refund.ne(linked.customer_id_order).any()
        or linked.store_id_refund.ne(linked.store_id_order).any()
        or linked.created_at_ist_refund.lt(linked.created_at_ist_order).any()
    ):
        raise ValueError("Refund metadata or chronology disagrees with original order")

    refund_by_order = refunds.groupby("base_order_id")["gmv"].sum().rename(
        "refund_gmv"
    )
    delivered = delivered.join(refund_by_order, on="order_id")
    delivered["refund_gmv"] = delivered["refund_gmv"].fillna(0.0)
    delivered["net_gmv"] = delivered["gmv"] + delivered["refund_gmv"]
    if delivered.net_gmv.lt(-0.01).any():
        raise ValueError("Refund exceeds original GMV")

    assignment_lookup = assignments.set_index("customer_id")["experiment_group"]
    delivered["experiment_group"] = delivered["customer_id"].map(assignment_lookup)
    if delivered["experiment_group"].isna().any():
        raise ValueError("A non-test delivered order has no experiment assignment.")

    delivered["order_date"] = delivered["created_at_ist"].dt.normalize()
    delivered["hour"] = delivered["created_at_ist"].dt.hour
    delivered["is_night"] = delivered["hour"].lt(4)
    delivered["hour_band"] = np.where(delivered["is_night"], "Night", "Day")
    delivered["since_launch"] = delivered["created_at_ist"].ge(LAUNCH)
    delivered["study_week"] = (
        (delivered["order_date"] - STUDY_START).dt.days // 7 + 1
    ).astype(int)
    delivered["launch_week"] = np.where(
        delivered["since_launch"],
        ((delivered["order_date"] - LAUNCH).dt.days // 7 + 1).astype(int),
        pd.NA,
    )
    delivered["on_time"] = delivered["delivered_minutes"].le(
        delivered["promised_minutes"]
    )

    rider_lookup = rider_costs.set_index("hour")["rider_cost_per_order"]
    delivered["rider_cost"] = delivered["hour"].map(rider_lookup)
    if delivered["rider_cost"].isna().any():
        raise ValueError("Missing rider cost for at least one order hour.")
    delivered["packaging_cost"] = PACKAGING_COST

    # Use the formula stated in the supplied cost sheet. Refund alternatives are
    # reported separately as sensitivities rather than changing the headline result.
    delivered["net_revenue"] = (
        GOODS_MARGIN
        * (delivered["gmv"] - delivered["discount"])
        + delivered["delivery_fee"]
    )
    delivered["variable_cm"] = (
        delivered["net_revenue"]
        - delivered["rider_cost"]
        - delivered["packaging_cost"]
    )

    enabled_stores = stores.loc[stores["night_enabled"]].copy()
    # The brief fixes a 16-week observation window; refund timestamps spill beyond it.
    analysis_end = STUDY_START + pd.Timedelta(days=111)
    if not delivered.order_date.between(STUDY_START, analysis_end).all():
        raise ValueError("Delivered order outside the specified study window")
    night_dates = pd.date_range(LAUNCH.normalize(), analysis_end, freq="D")
    store_nights = enabled_stores[["store_id", "city"]].merge(
        pd.DataFrame({"night_date": night_dates}), how="cross"
    )
    night_orders = delivered.loc[
        delivered["since_launch"] & delivered["is_night"]
    ].copy()
    if not night_orders.store_id.isin(enabled_stores.store_id).all():
        raise ValueError("Night order at a non-night-enabled store")
    night_counts = (
        night_orders.groupby(["store_id", "order_date"])
        .size()
        .rename("orders")
        .reset_index()
        .rename(columns={"order_date": "night_date"})
    )
    store_nights = store_nights.merge(
        night_counts, on=["store_id", "night_date"], how="left"
    )
    store_nights["orders"] = store_nights["orders"].fillna(0).astype(int)
    store_nights["store_cost"] = STORE_NIGHT_COST
    store_nights["cost_per_order"] = np.where(
        store_nights["orders"].gt(0),
        STORE_NIGHT_COST / store_nights["orders"],
        0.0,
    )
    store_nights["launch_week"] = (
        (store_nights["night_date"] - LAUNCH).dt.days // 7 + 1
    ).astype(int)

    allocation_lookup = store_nights.set_index(["store_id", "night_date"])[
        "cost_per_order"
    ]
    delivered["night_store_cost"] = 0.0
    night_index = pd.MultiIndex.from_frame(
        delivered.loc[
            delivered["since_launch"] & delivered["is_night"],
            ["store_id", "order_date"],
        ]
    )
    delivered.loc[
        delivered["since_launch"] & delivered["is_night"], "night_store_cost"
    ] = allocation_lookup.reindex(night_index).to_numpy()
    delivered["contribution_margin"] = (
        delivered["variable_cm"] - delivered["night_store_cost"]
    )

    post = delivered.loc[delivered["since_launch"]].copy()
    post_night = post.loc[post["is_night"]].copy()
    if delivered.loc[~delivered.since_launch, "is_night"].any():
        raise ValueError("Night order before launch")
    compliance = post_night.groupby("experiment_group").delivery_fee.agg(["count","min","max","mean"])
    compliance.reset_index().to_csv(output_dir / "treatment_compliance.csv", index=False)

    quality_rows = [
        ("Raw order rows", len(orders_raw), len(orders_raw), "Starting row count"),
        (
            "UTC timestamps",
            int(utc_mask.sum()),
            0,
            "Converted from UTC to Asia/Kolkata before time-window classification",
        ),
        (
            "Noncanonical city values",
            int(orders_raw["city"].ne(orders_raw["canonical_city"]).sum()),
            0,
            "Replaced order city with canonical store city",
        ),
        (
            "Duplicate order rows",
            duplicate_rows,
            0,
            "Validated normalized business fields and retained one row per order_id",
        ),
        (
            "Test rows after deduplication",
            test_rows_removed,
            0,
            "Removed rows flagged is_test",
        ),
        (
            "Unique refund rows after cleaning",
            len(refunds),
            len(refunds),
            "Retained and linked -R records to their delivered order",
        ),
        (
            "Clean delivered rows",
            int(clean_rows["status"].eq("DELIVERED").sum()),
            len(delivered),
            "Retained for order metrics",
        ),
    ]
    quality_audit = pd.DataFrame(
        quality_rows, columns=["issue", "rows_affected", "rows_after_fix", "fix"]
    )

    experiment_users = assignments[["customer_id", "experiment_group"]].copy()
    customer_city = customers.set_index("customer_id")["city"]
    experiment_users["city"] = experiment_users["customer_id"].map(customer_city)
    night_user_metrics = post_night.groupby("customer_id").agg(
        night_orders=("order_id", "size"),
        night_gmv=("gmv", "sum"),
        night_cm=("contribution_margin", "sum"),
    )
    experiment_users = experiment_users.join(night_user_metrics, on="customer_id")
    experiment_users[["night_orders", "night_gmv", "night_cm"]] = experiment_users[
        ["night_orders", "night_gmv", "night_cm"]
    ].fillna(0)
    experiment_users["converted"] = experiment_users["night_orders"].gt(0)

    experiment_summary = experiment_users.groupby("experiment_group").agg(
        assigned_users=("customer_id", "size"),
        converted_users=("converted", "sum"),
        conversion_rate=("converted", "mean"),
        night_orders=("night_orders", "sum"),
        orders_per_assigned_user=("night_orders", "mean"),
        night_gmv=("night_gmv", "sum"),
        contribution_margin=("night_cm", "sum"),
        margin_per_assigned_user=("night_cm", "mean"),
    )
    order_group_summary = post_night.groupby("experiment_group").agg(
        aov=("gmv", "mean"),
        margin_per_order=("contribution_margin", "mean"),
    )
    experiment_summary = experiment_summary.join(order_group_summary).reset_index()

    assignment_counts = assignments["experiment_group"].value_counts()
    idle_store_cost = store_nights.loc[store_nights.orders.eq(0), "store_cost"].sum()
    if idle_store_cost:
        shares = assignment_counts / assignment_counts.sum()
        experiment_summary["contribution_margin"] -= (
            experiment_summary["experiment_group"].map(shares) * idle_store_cost
        )
        experiment_summary["margin_per_assigned_user"] = (
            experiment_summary["contribution_margin"]
            / experiment_summary["assigned_users"]
        )
    srm_p_value = chisquare(
        assignment_counts, [len(assignments) / 2] * 2
    ).pvalue
    city_table = pd.crosstab(
        experiment_users["city"], experiment_users["experiment_group"]
    )
    city_balance_p_value = chi2_contingency(city_table)[1]
    experiment_checks = pd.DataFrame(
        [
            (
                "Sample-ratio mismatch",
                srm_p_value,
                "No imbalance detected" if srm_p_value >= 0.05 else "Investigate",
            ),
            (
                "Assignment balance by city",
                city_balance_p_value,
                "No imbalance detected" if city_balance_p_value >= 0.05 else "Investigate",
            ),
        ],
        columns=["check", "p_value", "result"],
    )

    weekly_orders = (
        post_night.groupby(["launch_week", "experiment_group"])
        .size()
        .unstack(fill_value=0)
    )
    weekly_orders = weekly_orders.div(assignment_counts, axis=1)
    weekly_orders["lift_pct"] = (
        weekly_orders["free_delivery"] / weekly_orders["control"] - 1
    ) * 100
    weekly_orders = weekly_orders.reset_index()

    night_customer_counts = post_night.groupby("customer_id").size()
    repeat_rate = night_customer_counts.ge(2).mean()
    band_summary = post.groupby("hour_band").agg(
        orders=("order_id", "size"),
        gmv=("gmv", "sum"),
        refunds=("refund_gmv", "sum"),
        net_gmv=("net_gmv", "sum"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        store_cost=("night_store_cost", "sum"),
        contribution_margin=("contribution_margin", "sum"),
        aov=("gmv", "mean"),
        on_time_pct=("on_time", lambda values: values.mean() * 100),
        margin_per_order=("contribution_margin", "mean"),
    )
    city_net_gmv = post.groupby("city")["net_gmv"].sum().sort_values(ascending=False)
    night_city_margin = post_night.groupby("city").agg(
        orders=("order_id", "size"),
        contribution_margin=("contribution_margin", "sum"),
        margin_per_order=("contribution_margin", "mean"),
    )
    refund_rates = (
        post.groupby("hour_band")
        .agg(refunded_gmv=("refund_gmv", lambda values: -values.sum()), gmv=("gmv", "sum"))
        .assign(refund_rate_pct=lambda frame: frame["refunded_gmv"] / frame["gmv"] * 100)
    )
    exp_index = experiment_summary.set_index("experiment_group")
    order_lift = (
        exp_index.loc["free_delivery", "orders_per_assigned_user"]
        / exp_index.loc["control", "orders_per_assigned_user"]
        - 1
    ) * 100

    answers = pd.DataFrame(
        [
            (1, "Delivered orders after cleaning", f"{len(delivered):,}"),
            (
                2,
                "Net GMV by city since launch",
                "; ".join(
                    f"{city}: INR {value:,.2f}"
                    for city, value in city_net_gmv.items()
                ),
            ),
            (
                3,
                "Share of orders since launch that are night orders",
                f"{post['is_night'].mean() * 100:.2f}%",
            ),
            (
                4,
                "Average order value",
                "; ".join(
                    f"{band}: INR {value:,.2f}"
                    for band, value in band_summary["aov"].items()
                ),
            ),
            (
                5,
                "On-time percentage",
                "; ".join(
                    f"{band}: {value:.2f}%"
                    for band, value in band_summary["on_time_pct"].items()
                ),
            ),
            (
                6,
                "Contribution margin per order",
                "; ".join(
                    f"{band}: INR {value:,.2f}"
                    for band, value in band_summary["margin_per_order"].items()
                ),
            ),
            (
                7,
                "City with most negative night margin per order",
                f"{night_city_margin['margin_per_order'].idxmin()}: "
                f"INR {night_city_margin['margin_per_order'].min():,.2f}",
            ),
            (
                8,
                "Night repeat rate",
                f"{repeat_rate * 100:.2f}%",
            ),
            (
                9,
                "Refund rate",
                "; ".join(
                    f"{band}: {value:.2f}%"
                    for band, value in refund_rates["refund_rate_pct"].items()
                ),
            ),
            (10, "Duplicate rows removed", f"{duplicate_rows:,}"),
            (11, "Raw rows timestamped in UTC", f"{int(utc_mask.sum()):,}"),
            (
                12,
                "Night orders per assigned user and lift",
                f"Free delivery: {exp_index.loc['free_delivery', 'orders_per_assigned_user']:.4f}; "
                f"Control: {exp_index.loc['control', 'orders_per_assigned_user']:.4f}; "
                f"Lift: {order_lift:.2f}%",
            ),
        ],
        columns=["question_number", "question", "answer"],
    )

    city_hour_economics = (
        post.groupby(["city", "hour", "hour_band"])
        .agg(
            orders=("order_id", "size"),
            gmv=("gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            store_cost=("night_store_cost", "sum"),
            contribution_margin=("contribution_margin", "sum"),
        )
        .reset_index()
    )
    city_hour_economics["margin_per_order"] = (
        city_hour_economics["contribution_margin"]
        / city_hour_economics["orders"]
    )
    idle_city_cost = (
        store_nights.loc[store_nights.orders.eq(0)]
        .groupby("city", as_index=False)["store_cost"].sum()
    )
    if len(idle_city_cost):
        idle_rows = idle_city_cost.rename(columns={"store_cost": "contribution_margin"})
        idle_rows["hour"] = -1
        idle_rows["hour_band"] = "Night"
        idle_rows["orders"] = 0
        for column in ["gmv", "net_revenue", "rider_cost", "packaging_cost"]:
            idle_rows[column] = 0.0
        idle_rows["store_cost"] = idle_rows["contribution_margin"]
        idle_rows["contribution_margin"] *= -1
        idle_rows["margin_per_order"] = np.nan
        city_hour_economics = pd.concat(
            [city_hour_economics, idle_rows[city_hour_economics.columns]],
            ignore_index=True,
        )

    export_columns = [
        "order_id",
        "customer_id",
        "store_id",
        "rider_id",
        "city",
        "created_at_ist",
        "order_date",
        "hour",
        "is_night",
        "hour_band",
        "since_launch",
        "study_week",
        "launch_week",
        "experiment_group",
        "gmv",
        "discount",
        "delivery_fee",
        "refund_gmv",
        "net_gmv",
        "promised_minutes",
        "delivered_minutes",
        "on_time",
        "rider_cost",
        "packaging_cost",
        "night_store_cost",
        "net_revenue",
        "variable_cm",
        "contribution_margin",
    ]
    delivered[export_columns].to_parquet(
        output_dir / "orders_analysis.parquet", index=False
    )
    assignments.to_parquet(output_dir / "experiment_assignment.parquet", index=False)
    store_nights.to_parquet(output_dir / "store_night_ledger.parquet", index=False)
    quality_audit.to_csv(output_dir / "quality_audit.csv", index=False)
    answers.to_csv(output_dir / "answers.csv", index=False)
    band_summary.reset_index().to_csv(output_dir / "band_summary.csv", index=False)
    night_city_margin.reset_index().to_csv(
        output_dir / "night_city_margin.csv", index=False
    )
    experiment_summary.to_csv(output_dir / "experiment_summary.csv", index=False)
    experiment_checks.to_csv(output_dir / "experiment_checks.csv", index=False)
    weekly_orders.to_csv(output_dir / "experiment_weekly.csv", index=False)
    city_hour_economics.to_csv(
        output_dir / "city_hour_economics.csv", index=False
    )

    metrics = {
        "raw_rows": len(orders_raw),
        "duplicate_rows_removed": duplicate_rows,
        "test_rows_removed_after_dedupe": test_rows_removed,
        "utc_rows": int(utc_mask.sum()),
        "city_values_corrected": int(
            orders_raw["city"].ne(orders_raw["canonical_city"]).sum()
        ),
        "clean_delivered_orders": len(delivered),
        "clean_refunds": len(refunds),
        "night_store_nights": len(store_nights),
        "zero_order_store_nights": int(store_nights["orders"].eq(0).sum()),
        "total_night_store_cost": float(store_nights["store_cost"].sum()),
        "refund_margin_assumption": (
            "Primary headline follows the supplied cost-sheet formula: "
            "22% of (GMV - discount) plus delivery fee. Refund treatments are sensitivities."
        ),
    }
    with (output_dir / "metrics.json").open("w", encoding="utf-8") as file:
        json.dump(metrics, file, indent=2)

    # Additional audit views distinguish sequential removals from overlapping issues.
    stages = [
        ("Raw events", len(orders_raw), 0),
        ("Unique events", len(deduplicated), duplicate_rows),
        ("Non-test events", len(clean_rows), test_rows_removed),
        ("Delivered orders", len(delivered),
         len(clean_rows) - len(delivered)),
    ]
    pd.DataFrame(stages, columns=["stage", "rows_remaining", "rows_removed"]).to_csv(
        output_dir / "cleaning_flow.csv", index=False)
    observed = [
        ("Exact duplicate rows", exact_duplicates, 0, "Subset of order-ID duplicates; do not double count"),
        ("Raw test rows", int(orders_raw.is_test.sum()), 0, "Remove after deduplication"),
        ("Cancelled non-test events", int(clean_rows.status.eq("CANCELLED").sum()), 0, "Excluded from delivered metrics"),
        ("Raw unknown customer IDs", int((~orders_raw.customer_id.isin(customers.customer_id)).sum()), 0, "All are flagged test orders"),
        ("Delivered discounts above GMV", int(delivered.discount.gt(delivered.gmv).sum()),
         int(delivered.discount.gt(delivered.gmv).sum()), "Retain observed spend; do not silently cap promotions"),
        ("Raw missing promo codes", int(orders_raw.promo_code.isna().sum()),
         int(delivered.promo_code.isna().sum()), "Means no code; keep null, not an invalid order"),
        ("Raw missing delivered duration", int(orders_raw.delivered_minutes.isna().sum()), 0,
         "All are non-delivered events; delivered durations complete"),
        ("Refunds after study end", int(refunds.created_at_ist.ge(analysis_end + pd.Timedelta(days=1)).sum()),
         int(refunds.created_at_ist.ge(analysis_end + pd.Timedelta(days=1)).sum()),
         "Attribute to original order date; do not extend operating calendar"),
        ("Conflicting normalized duplicates", sum(conflicts.values()), 0, "Fail build if any"),
        ("Zero-order enabled store-nights", int(store_nights.orders.eq(0).sum()),
         int(store_nights.orders.eq(0).sum()), "Retain cost even without orders"),
    ]
    quality_audit = pd.concat([quality_audit, pd.DataFrame(observed, columns=quality_audit.columns)])
    quality_audit.to_csv(output_dir / "quality_audit.csv", index=False)
    manifest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in input_dir.iterdir()
                if p.name in ["orders.csv", "customers.csv", "stores.csv", "riders.csv",
                              "experiment_assignment.csv", "cost_sheet.json", "cost_rider_by_hour.csv"]}
    (output_dir / "input_checksums.json").write_text(json.dumps(manifest, indent=2))
    # Import works both as a script and as a module.
    if __package__:
        from .extended_analysis import extend_analysis
        from .economics import summarize
        from .sql_answers import export_answers
        from .forecast import export_forecast
    else:
        from extended_analysis import extend_analysis
        from economics import summarize
        from sql_answers import export_answers
        from forecast import export_forecast
    extend_analysis(delivered, assignments, customers, store_nights, output_dir)
    bands = summarize(post, store_nights, ["hour_band"])
    bands.to_csv(output_dir / "band_summary.csv", index=False)
    cities = summarize(post_night, store_nights, ["city"])
    cities.to_csv(output_dir / "night_city_margin.csv", index=False)
    # Use ledger-aware results also in the human-readable answer table.
    answers.loc[answers.question_number.eq(6), "answer"] = "; ".join(
        f"{r.hour_band}: INR {r.margin_per_order:,.2f}" for r in bands.itertuples())
    worst = cities.loc[cities.margin_per_order.idxmin()]
    answers.loc[answers.question_number.eq(7), "answer"] = f"{worst.city}: INR {worst.margin_per_order:,.2f}"
    answers.to_csv(output_dir / "answers.csv", index=False)
    export_answers(output_dir)
    export_forecast(output_dir)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Zippto analysis artifacts.")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("data/processed")
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_args()
    build_analysis(arguments.input_dir, arguments.output_dir)
