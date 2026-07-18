"""
metrics_engine.py
------------------
Every metric here is defined with three things, per the task brief:
  1. What raw events it depends on
  2. The exact SQL/query used to compute it (so it can be reconciled)
  3. The decision it's meant to inform

Call get_metric(conn, name) to get {value, query, source_tables, decision}.
Call get_all_metrics(conn) for the full set used in the launch report.
"""
import sqlite3
import pandas as pd


def _run(conn, sql, params=()):
    return pd.read_sql_query(sql, conn, params=params)


# Each entry: name -> (sql, source_tables, decision_text, formatter)
METRIC_DEFINITIONS = {}


def metric(name, sql, source_tables, decision):
    METRIC_DEFINITIONS[name] = {"sql": sql, "source_tables": source_tables, "decision": decision}


# --- Growth & activity -------------------------------------------------
metric(
    "total_users",
    "SELECT COUNT(*) AS value FROM users",
    ["users"],
    "Baseline denominator for every per-user rate metric below.",
)
metric(
    "student_signups_last_30d",
    "SELECT COUNT(*) AS value FROM users WHERE role='student' AND signup_date >= date((SELECT MAX(signup_date) FROM users), '-29 days')",
    ["users"],
    "If this is flat/declining vs the prior 30d, marketing/acquisition needs attention.",
)
metric(
    "employer_signups_last_30d",
    "SELECT COUNT(*) AS value FROM users WHERE role='employer' AND signup_date >= date((SELECT MAX(signup_date) FROM users), '-29 days')",
    ["users"],
    "Employer-side growth drives job supply; a stall here caps the whole marketplace.",
)
metric(
    "dau_avg_last_7d",
    """SELECT AVG(daily) AS value FROM (
         SELECT date, COUNT(DISTINCT user_id) AS daily FROM sessions
         WHERE date >= date((SELECT MAX(date) FROM sessions), '-6 days')
         GROUP BY date)""",
    ["sessions"],
    "Core activity pulse; a drop here precedes revenue drops by design (funnel is downstream of activity).",
)
metric(
    "wau_last_week",
    "SELECT COUNT(DISTINCT user_id) AS value FROM sessions WHERE date >= date((SELECT MAX(date) FROM sessions), '-6 days')",
    ["sessions"],
    "Weekly reach — used for week-over-week growth comparisons in the exec summary.",
)
metric(
    "mau_last_30d",
    "SELECT COUNT(DISTINCT user_id) AS value FROM sessions WHERE date >= date((SELECT MAX(date) FROM sessions), '-29 days')",
    ["sessions"],
    "Monthly reach — the standard denominator for ARPU below.",
)
metric(
    "bounce_rate_last_30d",
    """SELECT ROUND(100.0 * SUM(bounce) / COUNT(*), 2) AS value FROM sessions
       WHERE date >= date((SELECT MAX(date) FROM sessions), '-29 days')""",
    ["sessions"],
    "Rising bounce rate signals a front-end/quality problem before it shows up in revenue.",
)
metric(
    "avg_session_duration_seconds_last_30d",
    """SELECT ROUND(AVG(duration_seconds), 1) AS value FROM sessions
       WHERE date >= date((SELECT MAX(date) FROM sessions), '-29 days')""",
    ["sessions"],
    "Engagement depth; paired with bounce rate to separate 'fewer visits' from 'worse visits'.",
)

# --- Retention / churn ---------------------------------------------------
metric(
    "week4_retention_rate",
    """WITH cohort AS (
         SELECT user_id, MIN(date) AS first_seen FROM sessions GROUP BY user_id
       ), retained AS (
         SELECT c.user_id FROM cohort c
         JOIN sessions s ON s.user_id = c.user_id
         WHERE s.date >= date(c.first_seen, '+21 days') AND s.date <= date(c.first_seen, '+28 days')
       )
       SELECT ROUND(100.0 * COUNT(DISTINCT retained.user_id) / COUNT(DISTINCT cohort.user_id), 2) AS value
       FROM cohort LEFT JOIN retained ON retained.user_id = cohort.user_id""",
    ["sessions"],
    "Standard week-4 retention; below-target retention justifies onboarding/engagement investment over pure acquisition spend.",
)
metric(
    "churned_users_no_session_30d",
    """SELECT COUNT(*) AS value FROM users u
       WHERE NOT EXISTS (
         SELECT 1 FROM sessions s WHERE s.user_id = u.user_id
         AND s.date >= date((SELECT MAX(date) FROM sessions), '-29 days')
       ) AND u.signup_date <= date((SELECT MAX(signup_date) FROM users), '-30 days')""",
    ["users", "sessions"],
    "Sizes the churn problem in absolute users, for prioritizing win-back campaigns.",
)

# --- Revenue --------------------------------------------------------------
metric(
    "total_revenue",
    "SELECT ROUND(SUM(amount), 2) AS value FROM payments WHERE status='success'",
    ["payments"],
    "Top-line number for the exec summary; only successful charges count as revenue.",
)
metric(
    "revenue_last_30d",
    "SELECT ROUND(SUM(amount), 2) AS value FROM payments WHERE status='success' AND date >= date((SELECT MAX(date) FROM payments), '-29 days')",
    ["payments"],
    "Recent revenue trend — compare to prior 30d to judge trajectory, not just total.",
)
metric(
    "payment_success_rate",
    "SELECT ROUND(100.0 * SUM(status='success') / COUNT(*), 2) AS value FROM payments",
    ["payments"],
    "A drop here is direct lost revenue; below ~90% warrants a payment-gateway investigation.",
)
metric(
    "arpu_last_30d",
    """SELECT ROUND(
         (SELECT SUM(amount) FROM payments WHERE status='success' AND date >= date((SELECT MAX(date) FROM payments), '-29 days'))
         / NULLIF((SELECT COUNT(DISTINCT user_id) FROM sessions WHERE date >= date((SELECT MAX(date) FROM sessions), '-29 days')), 0)
       , 2) AS value""",
    ["payments", "sessions"],
    "Revenue efficiency per active user; used to judge whether growth or monetization is the bottleneck.",
)
metric(
    "avg_revenue_per_employer",
    """SELECT ROUND(SUM(amount) / NULLIF(COUNT(DISTINCT employer_id), 0), 2) AS value
       FROM payments WHERE status='success'""",
    ["payments"],
    "Employers are the paying side; this sizes how much each paying employer is worth.",
)

# --- Funnel / marketplace efficacy ----------------------------------------
metric(
    "job_fill_rate",
    "SELECT ROUND(100.0 * SUM(status='filled') / COUNT(*), 2) AS value FROM jobs WHERE status != 'open'",
    ["jobs"],
    "Core marketplace liquidity metric on the demand side; low fill rate means employers aren't finding candidates.",
)
metric(
    "application_success_rate",
    "SELECT ROUND(100.0 * SUM(stage='accepted') / COUNT(*), 2) AS value FROM applications",
    ["applications"],
    "Student-side outcome metric; used alongside job_fill_rate to judge two-sided marketplace health.",
)
metric(
    "offer_acceptance_rate",
    """SELECT ROUND(100.0 * SUM(stage='accepted') / NULLIF(SUM(stage IN ('offer','accepted')), 0), 2) AS value
       FROM applications""",
    ["applications"],
    "Measures whether candidates accept offers made; low rate points to comp/offer-quality issues, not funnel issues.",
)
metric(
    "marketplace_liquidity_jobs_per_active_student",
    """SELECT ROUND(
         (SELECT COUNT(*) FROM jobs WHERE status='open') * 1.0 /
         NULLIF((SELECT COUNT(DISTINCT s.user_id) FROM sessions s JOIN users u ON u.user_id=s.user_id
                 WHERE u.role='student' AND s.date >= date((SELECT MAX(date) FROM sessions), '-29 days')), 0)
       , 4) AS value""",
    ["jobs", "sessions", "users"],
    "Open jobs per active student; too low means insufficient job supply, too high means insufficient demand.",
)


def get_metric(conn, name: str) -> dict:
    if name not in METRIC_DEFINITIONS:
        raise KeyError(f"Unknown metric: {name}")
    d = METRIC_DEFINITIONS[name]
    df = _run(conn, d["sql"])
    value = df["value"].iloc[0] if len(df) else None
    return {"name": name, "value": value, "sql": d["sql"], "source_tables": d["source_tables"], "decision": d["decision"]}


def get_all_metrics(conn) -> dict:
    return {name: get_metric(conn, name) for name in METRIC_DEFINITIONS}


if __name__ == "__main__":
    import database
    conn = database.build_database(verbose=False)
    for name, result in get_all_metrics(conn).items():
        print(f"{name:45s} = {result['value']}")
