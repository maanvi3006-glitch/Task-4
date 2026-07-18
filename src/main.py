"""
main.py
-------
Runs the full PlaceMux post-launch analytics pipeline end-to-end:

  generate/load data -> build SQLite -> compute metrics -> run funnel ->
  detect incidents -> validate/reconcile -> write all 3 deliverables

Usage:
    python src/main.py                 # full run, regenerates sample data
    python src/main.py --no-regen      # reuse existing data/*.csv
    python src/main.py --trace users 42   # trace a specific row back to source
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import database
import metrics_engine as me
import funnel_analysis as fa
import incident_detector as idet
import validation
import launch_report
import ranked_problems
import backlog_generator

REPORTS_DIR = os.path.join(os.path.dirname(__file__), "..", "reports")
PK_COL = {"users": "user_id", "sessions": "session_id", "jobs": "job_id",
          "applications": "application_id", "payments": "payment_id"}


def run_pipeline(regen_data: bool = True, verbose: bool = True):
    if regen_data:
        if verbose:
            print("== Step 1/6: generating sample dataset ==")
        import generate_sample_data  # noqa: F401  (executes on import)
    elif verbose:
        print("== Step 1/6: skipped data generation (--no-regen) ==")

    if verbose:
        print("\n== Step 2/6: building SQLite database from CSVs ==")
    conn = database.build_database(verbose=verbose)

    if verbose:
        print("\n== Step 3/6: computing metrics ==")
    metrics = me.get_all_metrics(conn)
    if verbose:
        for name, m in metrics.items():
            print(f"  {name:45s} = {m['value']}")

    if verbose:
        print("\n== Step 4/6: running funnel + incident detection ==")
    funnel_df = fa.overall_funnel(conn)
    problems = idet.detect_all(conn)
    if verbose:
        print(funnel_df.to_string(index=False))
        for p in problems:
            print(f"  [{p.severity}] {p.problem} ({p.pct_change:+.1f}%)")

    if verbose:
        print("\n== Step 5/6: validating / reconciling ==")
    checks = validation.run_all(conn)
    os.makedirs(REPORTS_DIR, exist_ok=True)
    with open(os.path.join(REPORTS_DIR, "validation_results.json"), "w") as f:
        json.dump(checks, f, indent=2, default=str)
    if verbose:
        for c in checks:
            print(f"  {c['check']}: {'skipped' if c.get('skipped') else ('OK' if c.get('match', c.get('clean', True)) else 'FLAGGED')}")

    if verbose:
        print("\n== Step 6/6: writing deliverables to reports/ ==")
    report_md = launch_report.build_report(conn)
    with open(os.path.join(REPORTS_DIR, "launch_performance_report.md"), "w") as f:
        f.write(report_md)

    problems_md = ranked_problems.build_report(conn)
    with open(os.path.join(REPORTS_DIR, "ranked_problems.md"), "w") as f:
        f.write(problems_md)

    backlog_rows = backlog_generator.build_backlog(conn)
    import csv
    with open(os.path.join(REPORTS_DIR, "phase3_backlog.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=backlog_generator.FIELDS)
        writer.writeheader()
        writer.writerows(backlog_rows)

    if verbose:
        print(f"  reports/launch_performance_report.md")
        print(f"  reports/ranked_problems.md")
        print(f"  reports/phase3_backlog.csv ({len(backlog_rows)} items)")
        print(f"  reports/validation_results.json")
        print("\nPipeline complete.")

    return conn


def trace_row(conn, table: str, row_id):
    result = database.trace(conn, table, PK_COL[table], row_id)
    print(json.dumps(result, indent=2, default=str))


def demo_failure_path(conn):
    """Deliberately breaks the pipeline on a bad table name to show it fails
    loudly and legibly rather than silently returning wrong numbers."""
    print("\n== Demonstrating failure path (intentional) ==")
    try:
        database.trace(conn, "not_a_real_table", "id", 1)
    except Exception as e:
        print(f"Correctly raised: {type(e).__name__}: {e}")
    try:
        me.get_metric(conn, "not_a_real_metric")
    except KeyError as e:
        print(f"Correctly raised: KeyError: {e}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-regen", action="store_true", help="reuse existing data/*.csv instead of regenerating")
    parser.add_argument("--trace", nargs=2, metavar=("TABLE", "ROW_ID"), help="trace a row back to source, e.g. --trace users 42")
    parser.add_argument("--demo-failure", action="store_true", help="run the intentional failure-path demo")
    args = parser.parse_args()

    conn = run_pipeline(regen_data=not args.no_regen)

    if args.trace:
        table, row_id = args.trace
        trace_row(conn, table, int(row_id) if row_id.isdigit() else row_id)

    if args.demo_failure:
        demo_failure_path(conn)
