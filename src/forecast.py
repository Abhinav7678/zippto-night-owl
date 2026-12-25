"""Short-history forecasts of fulfilled night orders, not latent demand."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t

METHODS = ("Last week (baseline)", "Recent 4-week mean")
LIMITATIONS = (
    "Only eight post-launch weeks are available: four one-week validation origins "
    "and just one four-week origin. Model selection and reported performance use "
    "the same small validation sample, not a separate final test set. The 80% and "
    "95% ranges are pointwise, model-based prediction intervals, not empirically "
    "calibrated coverage or confidence intervals for the mean. They exclude "
    "uncertainty about model selection, promotions, holidays and capacity changes. "
    "Forecasts describe delivered night orders across all four cities, not unmet "
    "demand, and assume the same stores, operating hours and fee-waiver mix. They "
    "do not forecast the effect of the CFO memo's proposed policy."
)
INTERVAL_METHOD = (
    "Baseline: a no-drift random walk with independent Gaussian weekly increments; "
    "sigma is the RMS of all training first differences. Half-width = "
    "t_quantile(n-1) * sigma * sqrt(horizon). Recent mean: independent Gaussian "
    "weekly levels in the latest four weeks; half-width = t_quantile(3) * "
    "sample_sd * sqrt(1+1/4). Bounds are rounded outward and floored at zero. "
    "These strong assumptions are unverified with eight weeks; flat histories "
    "can produce zero-width ranges."
)


def weekly_night_orders(orders: pd.DataFrame, ledger: pd.DataFrame) -> pd.DataFrame:
    dates = pd.DatetimeIndex(ledger.night_date.drop_duplicates()).sort_values()
    if (
        len(dates) != 56 or dates[0].day_of_week != 0
        or not dates.equals(pd.date_range(dates[0], periods=56, freq="D"))
    ):
        raise ValueError("Forecast requires a complete eight-week store-night calendar")
    night = orders.loc[orders.since_launch & orders.is_night]
    if night.order_date.isna().any() or not night.order_date.isin(dates).all():
        raise ValueError("Night order outside the forecast calendar")
    counts = night.groupby("order_date").size().reindex(dates, fill_value=0)
    weekly = counts.resample("W-MON", closed="left", label="left").sum()
    return pd.DataFrame({
        "week_start": weekly.index,
        "week_end": weekly.index + pd.Timedelta(days=6),
        "orders": weekly.to_numpy(),
    })


def predict(history, method: str, horizon: int = 4) -> pd.DataFrame:
    y = np.asarray(history, dtype=float)
    if y.ndim != 1 or len(y) < 4 or not np.isfinite(y).all() or (y < 0).any():
        raise ValueError("Forecast history must contain at least four finite nonnegative weeks")
    if method not in METHODS or horizon not in range(1, 5):
        raise ValueError("Unknown forecast method or horizon outside 1-4 weeks")
    steps = np.arange(1, horizon + 1)
    if method == METHODS[0]:
        point = y[-1]
        scale = np.sqrt(np.mean(np.diff(y)**2)) * np.sqrt(steps)
        degrees = len(y) - 1
    else:
        point = y[-4:].mean()
        scale = np.full(horizon, y[-4:].std(ddof=1) * np.sqrt(1.25))
        degrees = 3
    result = pd.DataFrame({"horizon": steps, "forecast_orders": point})
    for level in (80, 95):
        width = t.ppf(0.5 + level / 200, degrees) * scale
        result[f"lower_{level}"] = np.floor(np.maximum(0, point - width)).astype(int)
        result[f"upper_{level}"] = np.ceil(point + width).astype(int)
    return result


def backtest(weekly: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    for origin in range(4, len(weekly)):
        history = weekly.orders.iloc[:origin].to_numpy()
        for method in METHODS:
            forecast = predict(history, method, min(4, len(weekly) - origin))
            for row in forecast.to_dict("records"):
                target = weekly.iloc[origin + row["horizon"] - 1]
                rows.append({
                    "method": method, "training_weeks": origin,
                    "train_end": weekly.week_end.iloc[origin - 1],
                    "target_start": target.week_start,
                    "actual_orders": int(target.orders), **row,
                })
    detail = pd.DataFrame(rows)
    detail["error"] = detail.actual_orders - detail.forecast_orders
    scores = []
    for (method, horizon), frame in detail.groupby(["method", "horizon"], sort=False):
        total = frame.actual_orders.sum()
        scores.append({
            "method": method, "horizon": int(horizon), "folds": len(frame),
            "mae_orders": frame.error.abs().mean(),
            "rmse_orders": np.sqrt(np.mean(frame.error**2)),
            "wape_pct": 100 * frame.error.abs().sum() / total if total else np.nan,
            "coverage_95_pct": 100 * frame.actual_orders.between(
                frame.lower_95, frame.upper_95).mean(),
        })
    return detail, pd.DataFrame(scores)


def build_forecast(orders: pd.DataFrame, ledger: pd.DataFrame):
    history = weekly_night_orders(orders, ledger)
    detail, scores = backtest(history)
    one_step = scores.loc[scores.horizon.eq(1)].set_index("method")
    # Prefer the baseline on a tie; do not claim a more complex model is superior.
    selected = min(METHODS, key=lambda method: one_step.loc[method, "mae_orders"])
    weekly = predict(history.orders.to_numpy(), selected)
    weekly.insert(0, "week_start", history.week_end.iloc[-1]
                  + pd.to_timedelta(1 + 7 * (weekly.horizon - 1), unit="D"))
    weekly.insert(1, "week_end", weekly.week_start + pd.Timedelta(days=6))
    weekly["method"] = selected
    metadata = {
        "as_of": history.week_end.iloc[-1].date().isoformat(),
        "selected_method": selected,
        "selection": "Lowest rolling-origin one-week MAE; baseline wins ties.",
        "training_weeks": len(history),
        "four_week_point_total": float(weekly.forecast_orders.sum()),
        "interval_method": INTERVAL_METHOD,
        "limitations": LIMITATIONS,
        "total_warning": "Do not sum weekly interval bounds to infer a 95% total interval.",
    }
    return history, weekly, detail, scores, metadata


def export_forecast(output: Path) -> None:
    files = ("orders_analysis.parquet", "store_night_ledger.parquet")
    orders, ledger = [pd.read_parquet(output / name) for name in files]
    history, weekly, detail, scores, metadata = build_forecast(orders, ledger)
    metadata["input_sha256"] = {
        name: hashlib.sha256((output / name).read_bytes()).hexdigest() for name in files
    }
    for name, frame in [
        ("forecast_history", history), ("forecast_weekly", weekly),
        ("forecast_backtest", detail), ("forecast_scores", scores),
    ]:
        frame.to_csv(output / f"{name}.csv", index=False)
    (output / "forecast_metadata.json").write_text(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rebuild the night-demand forecast from processed data")
    parser.add_argument("--data-dir", type=Path,
                        default=Path(__file__).resolve().parents[1] / "data/processed")
    export_forecast(parser.parse_args().data_dir)
