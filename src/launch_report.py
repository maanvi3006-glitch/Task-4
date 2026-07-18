"""
launch_report.py
-----------------
Generates the "Launch Performance Report on real data (funnel, revenue,
retention, quality)" deliverable. Every number is printed with the query
that produced it and the decision it's meant to inform.
"""
import os
from datetime import datetime, timezone

import database
import metrics_engine as me
import funnel_analysis as fa
import validation

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "reports")


def _metric_line(conn, name: str) -> str:
    m = me.get_metric(conn, name)
    return f"- **{name}** = `{m['value']}`\n  - Source: `{m['sql'].strip()[:200]}`\n  - Decision this informs: {m['decision']}\n"


def build_report(conn) -> str:
    lines = []
    lines.append("# PlaceMux — Launch Performance Report\n")
    lines.append(f"_Generated {datetime.now(timezone.utc).isoformat()}Z_\n")
    lines.append(
        "\n**Data source note:** this report runs on a generated sample dataset "
        "(`data/*.csv`), used as a stand-in because no real production exports "
        "were available. The pipeline, queries, and every number below are real "
        "and traceable to `db/placemux.db` — only the underlying rows are "
        "synthetic. See `data/ground_truth_incidents.json` for what was "
        "deliberately injected, and `reports/validation_results.json` for "
        "reconciliation checks.\n"
    )

    # --- Funnel ---
    lines.append("\n## 1. Funnel\n")
    lines.append(
        "Definition: Visitor -> Registration -> Verification -> Profile Completion -> "
        "Job Search -> Application -> Interview -> Offer -> Acceptance -> Payment. "
        "'Visitor' and 'Job Search' are approximated from session behavior (any "
        "session vs. a session with >1 page view) since there is no separate "
        "page-tagged event log in this dataset — stated here explicitly rather "
        "than presented as precise.\n"
    )
    funnel_df = fa.overall_funnel(conn)
    lines.append("\n| Stage | Count | Conv. from prev | Conv. from visitor |\n|---|---|---|---|\n")
    for row in funnel_df.itertuples():
        prev = f"{row.conversion_from_prev_pct}%" if row.conversion_from_prev_pct == row.conversion_from_prev_pct else "—"
        lines.append(f"| {row.stage} | {row.count} | {prev} | {row.conversion_from_visitor_pct}% |\n")
    lines.append(
        "\n**Decision this drives:** the largest single-stage drop is "
        f"**{funnel_df.iloc[funnel_df['conversion_from_prev_pct'].fillna(100).idxmin()]['stage']}** "
        f"at {funnel_df['conversion_from_prev_pct'].min():.1f}% conversion from the prior stage — "
        "this is the stage the team should invest in first if the goal is more completed placements, "
        "all else equal.\n"
    )

    # --- Revenue ---
    lines.append("\n## 2. Revenue\n")
    for name in ["total_revenue", "revenue_last_30d", "payment_success_rate", "arpu_last_30d", "avg_revenue_per_employer"]:
        lines.append(_metric_line(conn, name))

    # --- Retention ---
    lines.append("\n## 3. Retention\n")
    for name in ["week4_retention_rate", "churned_users_no_session_30d", "dau_avg_last_7d", "wau_last_week", "mau_last_30d"]:
        lines.append(_metric_line(conn, name))

    # --- Quality ---
    lines.append("\n## 4. Quality\n")
    for name in ["bounce_rate_last_30d", "avg_session_duration_seconds_last_30d", "job_fill_rate",
                 "application_success_rate", "offer_acceptance_rate", "marketplace_liquidity_jobs_per_active_student"]:
        lines.append(_metric_line(conn, name))

    # --- Growth ---
    lines.append("\n## 5. Growth\n")
    for name in ["total_users", "student_signups_last_30d", "employer_signups_last_30d"]:
        lines.append(_metric_line(conn, name))

    # --- Validation ---
    lines.append("\n## 6. Validation & Reconciliation\n")
    checks = validation.run_all(conn)
    for c in checks:
        if c.get("skipped"):
            continue
        if "match" in c:
            status = "PASS" if c["match"] else "FAIL"
            lines.append(f"- [{status}] {c['check']}: SQL path = `{c.get('via_sql_metric')}`, "
                          f"independent path = `{c.get('via_independent_pandas_path', c.get('via_independent_distinct_count'))}`\n")
        elif "issues" in c:
            status = "CLEAN" if c["clean"] else "FLAGGED"
            lines.append(f"- [{status}] {c['check']}\n")
            for issue in c["issues"]:
                lines.append(f"  - {issue}\n")

    lines.append(
        "\n**Uncertainty note:** funnel conversion percentages beyond 'Application' are based on "
        "n < 2,000 events per stage; treat single-digit differences between categories/segments as "
        "noise unless the underlying n is stated alongside the number.\n"
    )
    return "".join(lines)


if __name__ == "__main__":
    conn = database.build_database(verbose=False)
    report = build_report(conn)
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "launch_performance_report.md")
    with open(path, "w") as f:
        f.write(report)
    print(f"Wrote {path}")
