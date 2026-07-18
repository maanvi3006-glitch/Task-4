"""
validation.py
--------------
Reconciles headline metrics against independently-computed raw counts (a
different query path than metrics_engine uses), sanity-checks magnitudes,
and — since this run uses generated sample data — checks incident_detector's
findings against the ground-truth incidents that were injected, the same
way you'd reconcile against a source system.
"""
import json
import os
import pandas as pd

import database
import metrics_engine as me
import incident_detector as idet

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


def reconcile_total_revenue(conn) -> dict:
    """Recomputes total revenue via a totally independent query path
    (manual pandas groupby instead of SQL SUM) and checks they agree."""
    via_metric = me.get_metric(conn, "total_revenue")["value"]
    payments = pd.read_sql_query("SELECT * FROM payments", conn)
    via_independent = payments.loc[payments.status == "success", "amount"].sum().round(2)
    return {
        "check": "total_revenue reconciliation",
        "via_sql_metric": via_metric,
        "via_independent_pandas_path": float(via_independent),
        "match": abs(via_metric - via_independent) < 0.01,
    }


def reconcile_user_counts(conn) -> dict:
    via_metric = me.get_metric(conn, "total_users")["value"]
    users = pd.read_sql_query("SELECT COUNT(DISTINCT user_id) AS n FROM users", conn)
    via_independent = int(users["n"].iloc[0])
    return {
        "check": "total_users reconciliation (dedup check)",
        "via_sql_metric": via_metric,
        "via_independent_distinct_count": via_independent,
        "match": via_metric == via_independent,
    }


def sanity_check_funnel_monotonic(funnel_df: pd.DataFrame) -> dict:
    """A funnel's raw counts should generally decrease stage over stage,
    except where a stage definition legitimately draws from a larger pool
    (flagged, not silently ignored)."""
    issues = []
    counts = funnel_df["count"].tolist()
    stages = funnel_df["stage"].tolist()
    for i in range(1, len(counts)):
        if counts[i] > counts[i - 1]:
            issues.append(
                f"Stage '{stages[i]}' ({counts[i]}) exceeds prior stage '{stages[i-1]}' ({counts[i-1]}) — "
                f"expected if the stage is measured over a broader population (see funnel definition notes)."
            )
    return {"check": "funnel monotonicity", "issues": issues, "clean": len(issues) == 0}


def validate_against_ground_truth(conn) -> dict:
    """Only meaningful because this run uses generated sample data with known
    injected incidents. On real data there is no ground truth file and this
    check is skipped — it exists here purely to validate the DETECTOR itself,
    not to validate the business findings."""
    gt_path = os.path.join(DATA_DIR, "ground_truth_incidents.json")
    if not os.path.exists(gt_path):
        return {"check": "detector validation vs ground truth", "skipped": True,
                "reason": "no ground_truth_incidents.json (expected on real data)"}
    with open(gt_path) as f:
        gt = json.load(f)
    detected = idet.detect_all(conn)
    detected_kpis = {p.affected_kpi for p in detected}
    results = []
    for inc in gt["incidents"]:
        matched = any(
            (inc["type"] == "traffic_quality_drop" and "bounce_rate_pct" in detected_kpis)
            or (inc["type"] == "traffic_quality_drop" and "avg_session_duration_seconds" in detected_kpis)
            or (inc["type"] == "funnel_conversion_drop" and "offer_acceptance_rate / funnel conversion" in detected_kpis)
            or (inc["type"] == "payment_failure_spike" and "payment_success_rate" in detected_kpis)
            for _ in [None]
        )
        results.append({"incident_id": inc["id"], "type": inc["type"], "window": inc["window"], "detected": matched})
    return {"check": "detector validation vs ground truth", "skipped": False, "results": results}


def run_all(conn) -> list:
    import funnel_analysis as fa
    checks = [
        reconcile_total_revenue(conn),
        reconcile_user_counts(conn),
        sanity_check_funnel_monotonic(fa.overall_funnel(conn)),
        validate_against_ground_truth(conn),
    ]
    return checks


if __name__ == "__main__":
    conn = database.build_database(verbose=False)
    for check in run_all(conn):
        print(json.dumps(check, indent=2, default=str))
