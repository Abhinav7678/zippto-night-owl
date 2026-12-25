"""Execute each required query and attach its result to the answer table."""
import json
import re
from pathlib import Path

import duckdb
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]


def execute_answers(output, question_number=None):
    if question_number is not None and question_number not in range(1, 13):
        raise ValueError("Only question numbers 1-12 are supported")
    text = (ROOT / "analysis/answers.sql").read_text()
    matches = list(re.finditer(r"-- Q(\d+):", text))
    connection = duckdb.connect()
    for name, filename in [
        ("orders", "orders_analysis.parquet"),
        ("assignments", "experiment_assignment.parquet"),
        ("store_nights", "store_night_ledger.parquet"),
    ]:
        connection.register(name, pd.read_parquet(output / filename))
    connection.register("quality_audit", pd.read_csv(output / "quality_audit.csv"))
    answers = []
    for i, match in enumerate(matches):
        if question_number is not None and int(match.group(1)) != question_number:
            continue
        sql = text[match.start():matches[i+1].start() if i+1 < len(matches) else len(text)].strip()
        result = connection.execute(sql).fetchdf()
        answers.append({"question_number": int(match.group(1)), "query": sql,
                        "result": json.loads(result.to_json(orient="records"))})
    connection.close()
    return answers


def export_answers(output):
    results = execute_answers(output)
    table = pd.read_csv(output / "answers.csv")
    # Format the public answer directly from the executed SQL, not a second calculation.
    rendered = []
    for item in results:
        q, rows = item["question_number"], item["result"]
        first = rows[0]
        if q in (1, 10, 11):
            rendered.append(f"{next(iter(first.values())):,}")
        elif q == 2:
            rendered.append("; ".join(f"{r['city']}: INR {r['net_gmv']:,.2f}" for r in rows))
        elif q in (3, 8):
            rendered.append(f"{first['night_share_pct' if q == 3 else 'repeat_rate_pct']:.2f}%")
        elif q in (4, 5, 6, 9):
            column = {4:"average_order_value",5:"on_time_pct",6:"contribution_margin_per_order",9:"refund_rate_pct"}[q]
            rendered.append("; ".join(
                f"{r['hour_band']}: {r[column]:.2f}%" if q in (5,9)
                else f"{r['hour_band']}: INR {r[column]:,.2f}" for r in rows))
        elif q == 7:
            rendered.append(f"{first['city']}: INR {first['margin_per_night_order']:,.2f}")
        elif q == 12:
            groups = {r["experiment_group"]:r for r in rows}
            rendered.append(
                f"Free delivery: {groups['free_delivery']['orders_per_assigned_user']:.4f}; "
                f"Control: {groups['control']['orders_per_assigned_user']:.4f}; "
                f"Lift: {groups['free_delivery']['lift_vs_control_pct']:.2f}%")
    table["answer"] = rendered
    table["sql"] = [x["query"] for x in results]
    table["query_result"] = [json.dumps(x["result"]) for x in results]
    table.to_csv(output / "answers.csv", index=False)
    (output / "answers_with_queries.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    export_answers(ROOT / "data/processed")
