"""User-level inference, sensitivity, and a descriptive daytime-spillover bonus."""
import numpy as np
import pandas as pd
from scipy.stats import norm, ttest_ind


def effect(control, treatment):
    a, b = np.asarray(control, dtype=float), np.asarray(treatment, dtype=float)
    diff = b.mean() - a.mean()
    test = ttest_ind(b, a, equal_var=False)
    interval = test.confidence_interval()
    return diff, float(interval.low), float(interval.high), float(test.pvalue)


def ratio_test(users, numerator, denominator):
    stats = []
    for group in ["control", "free_delivery"]:
        frame = users.loc[users.experiment_group.eq(group)]
        x, y = frame[numerator].to_numpy(), frame[denominator].to_numpy()
        ratio = x.mean() / y.mean()
        influence = (x - ratio * y) / y.mean()
        stats.append((ratio, influence.var(ddof=1) / len(frame)))
    delta = stats[1][0] - stats[0][0]
    se = np.sqrt(stats[0][1] + stats[1][1])
    return delta, delta - 1.96 * se, delta + 1.96 * se, 2 * norm.sf(abs(delta / se))


def extend_analysis(orders, assignments, customers, ledger, output):
    post = orders.loc[orders.since_launch]
    night = post.loc[post.is_night]
    users = assignments.merge(customers, on="customer_id", validate="one_to_one")
    for label, frame in [
        ("night", night), ("day", post.loc[~post.is_night]),
        ("pre", orders.loc[~orders.since_launch]),
    ]:
        sums = frame.groupby("customer_id").agg(
            orders=("order_id", "size"), gmv=("gmv", "sum"),
            variable_cm=("variable_cm", "sum"), cm=("contribution_margin", "sum"),
        ).add_prefix(label + "_")
        users = users.join(sums, on="customer_id")
        users[sums.columns] = users[sums.columns].fillna(0)
    users["converted"] = users.night_orders.gt(0).astype(int)
    users["signup_age_days"] = (
        pd.Timestamp("2026-09-28") - pd.to_datetime(users.signup_date)
    ).dt.days
    tests = []
    for metric in ["converted", "night_orders", "night_variable_cm", "night_cm", "day_orders"]:
        a = users.loc[users.experiment_group.eq("control"), metric]
        b = users.loc[users.experiment_group.eq("free_delivery"), metric]
        tests.append((metric, *effect(a, b), "User-level Welch t interval/test"))
    tests.append(("aov", *ratio_test(users, "night_gmv", "night_orders"),
                  "User-clustered delta method for ratio of totals"))
    pd.DataFrame(tests, columns=[
        "metric", "free_minus_control", "ci_95_low", "ci_95_high", "p_value", "method",
    ]).to_csv(output / "experiment_tests.csv", index=False)
    balance = []
    for metric in ["pre_orders", "pre_gmv", "signup_age_days"]:
        a = users.loc[users.experiment_group.eq("control"), metric]
        b = users.loc[users.experiment_group.eq("free_delivery"), metric]
        smd = (b.mean() - a.mean()) / np.sqrt((a.var() + b.var()) / 2)
        balance.append((metric, a.mean(), b.mean(), smd, effect(a, b)[3]))
    pd.DataFrame(balance, columns=["metric", "control_mean", "free_mean", "standardized_difference", "p_value"]).to_csv(output / "baseline_balance.csv", index=False)
    weekly = []
    weekly_matrix = pd.DataFrame(index=users.customer_id)
    for week in range(1, 9):
        counts = night.loc[night.launch_week.eq(week)].groupby("customer_id").size()
        weekly_matrix[week] = counts.reindex(weekly_matrix.index, fill_value=0)
        a = weekly_matrix.loc[users.loc[users.experiment_group.eq("control"), "customer_id"], week]
        b = weekly_matrix.loc[users.loc[users.experiment_group.eq("free_delivery"), "customer_id"], week]
        weekly.append((week, a.mean(), b.mean(), (b.mean()/a.mean()-1)*100, *effect(a,b)))
    pd.DataFrame(weekly, columns=["launch_week", "control", "free_delivery", "lift_pct",
        "difference", "ci_95_low", "ci_95_high", "p_value"]).to_csv(output / "experiment_weekly.csv", index=False)
    # Compare late and early windows within each user before contrasting groups.
    change = weekly_matrix[[7,8]].mean(axis=1) - weekly_matrix[[1,2]].mean(axis=1)
    a = change.reindex(users.loc[users.experiment_group.eq("control"), "customer_id"])
    b = change.reindex(users.loc[users.experiment_group.eq("free_delivery"), "customer_id"])
    pd.DataFrame([("Late (7-8) minus early (1-2) weekly treatment effect", *effect(a,b))],
        columns=["contrast", "difference", "ci_95_low", "ci_95_high", "p_value"]).to_csv(output / "novelty_test.csv", index=False)
    sensitivity = []
    for band, frame in post.groupby("hour_band"):
        fixed = ledger.store_cost.sum() if band == "Night" else 0
        for name, adjustment in [
            ("Refund-adjusted base (primary assumption)", 0.0),
            ("Literal cost note: no refund adjustment", -0.22*frame.refund_gmv.sum()),
            ("Full refund cash loss (stress case)", 0.78*frame.refund_gmv.sum()),
        ]:
            margin = frame.variable_cm.sum() + adjustment - fixed
            sensitivity.append((band, name, margin, margin / len(frame)))
    pd.DataFrame(sensitivity, columns=["hour_band", "scenario", "margin", "margin_per_order"]).to_csv(output / "refund_sensitivity.csv", index=False)
    users["night_user"] = users.night_orders.gt(0)
    bonus = users.groupby("night_user").agg(
        customers=("customer_id","size"), day_orders_per_user=("day_orders","mean"),
        pre_orders_per_user=("pre_orders","mean"))
    bonus.reset_index().to_csv(output / "daytime_bonus.csv", index=False)
    # Historical group fixed-cost allocations are descriptive; variable contribution is ITT.
    users.groupby("experiment_group").agg(
        variable_cm_per_user=("night_variable_cm","mean"),
        day_orders_per_user=("day_orders","mean"),
    ).reset_index().to_csv(output / "experiment_extra.csv", index=False)
