"""
funnel_analysis.py
-------------------
Computes the PlaceMux funnel:

  Visitor -> Registration -> Verification -> Profile Completion ->
  Job Search -> Application -> Interview -> Offer -> Acceptance -> Payment

"Visitor" and "Job Search" are approximated from session behavior (any
session vs. a session with >1 page view, as a proxy for browsing jobs) since
there is no separate page-view-level event log in this dataset. That
approximation is stated explicitly here and in the report, rather than
presented as if it were a precise page-tagged event.
"""
import pandas as pd


def _tables(conn):
    users = pd.read_sql_query("SELECT * FROM users", conn)
    sessions = pd.read_sql_query("SELECT * FROM sessions", conn)
    applications = pd.read_sql_query("SELECT * FROM applications", conn)
    payments = pd.read_sql_query("SELECT * FROM payments", conn)
    return users, sessions, applications, payments


def overall_funnel(conn) -> pd.DataFrame:
    users, sessions, applications, payments = _tables(conn)
    students = users[users.role == "student"]

    n_visitors = sessions.user_id.nunique()
    n_registered = students.user_id.nunique()
    n_verified = students[students.verified.astype(str).isin(["1", "True", "true"])].user_id.nunique()
    n_profile_complete = students[students.profile_completed.astype(str).isin(["1", "True", "true"])].user_id.nunique()
    job_search_users = sessions[sessions.pages_viewed > 1].user_id.nunique()
    n_applied = applications.user_id.nunique()
    n_interview = applications[applications.stage.isin(["interview", "offer", "accepted"])].user_id.nunique()
    n_offer = applications[applications.stage.isin(["offer", "accepted"])].user_id.nunique()
    n_accepted = applications[applications.stage == "accepted"].user_id.nunique()
    paying_employers = payments[payments.status == "success"].employer_id.nunique()

    stages = [
        ("Visitor (any session)", n_visitors),
        ("Registration", n_registered),
        ("Verification", n_verified),
        ("Profile Completion", n_profile_complete),
        ("Job Search (session w/ >1 page)", job_search_users),
        ("Application", n_applied),
        ("Interview", n_interview),
        ("Offer", n_offer),
        ("Acceptance", n_accepted),
        ("Payment (distinct paying employers)", paying_employers),
    ]
    df = pd.DataFrame(stages, columns=["stage", "count"])
    df["conversion_from_prev_pct"] = (df["count"] / df["count"].shift(1) * 100).round(2)
    df["conversion_from_visitor_pct"] = (df["count"] / df["count"].iloc[0] * 100).round(2)
    return df


def weekly_stage_conversion(conn, from_stage: str, to_stages: list, date_col="stage_date",
                             also_reached_from_stage: list = None) -> pd.DataFrame:
    """Generic weekly conversion tracker used by the incident detector, e.g.
    interview -> offer conversion by week.

    IMPORTANT: applications.stage records the FURTHEST stage an application
    reached, not a full event history. 'rejected' can only occur after an
    application reached the interview stage in this data model (confirmed
    against the generator), so it must be included in the "reached from_stage"
    denominator via also_reached_from_stage, or the conversion rate is
    artificially inflated toward 100% by excluding everyone who was
    interviewed and then rejected.
    """
    applications = pd.read_sql_query("SELECT * FROM applications", conn)
    applications["stage_date"] = pd.to_datetime(applications["stage_date"])
    applications["week"] = applications["stage_date"].dt.to_period("W").apply(lambda p: p.start_time.date())

    reached_from = [from_stage] + to_stages + (also_reached_from_stage or [])
    from_df = applications[applications.stage.isin(reached_from)]
    weekly = from_df.groupby("week").agg(
        reached_from_stage=("application_id", "count"),
        reached_to_stage=("stage", lambda s: s.isin(to_stages).sum()),
    ).reset_index()
    weekly["conversion_pct"] = (weekly.reached_to_stage / weekly.reached_from_stage * 100).round(2)
    return weekly


def daily_bounce_and_duration(conn) -> pd.DataFrame:
    sessions = pd.read_sql_query("SELECT * FROM sessions", conn)
    sessions["bounce"] = sessions["bounce"].astype(str).isin(["1", "True", "true"])
    daily = sessions.groupby("date").agg(
        sessions=("session_id", "count"),
        bounce_rate_pct=("bounce", lambda s: round(100 * s.mean(), 2)),
        avg_duration_seconds=("duration_seconds", lambda s: round(s.mean(), 1)),
    ).reset_index()
    return daily


def daily_payment_success(conn) -> pd.DataFrame:
    payments = pd.read_sql_query("SELECT * FROM payments", conn)
    daily = payments.groupby("date").agg(
        attempts=("payment_id", "count"),
        successes=("status", lambda s: (s == "success").sum()),
        revenue=("amount", lambda s: s[payments.loc[s.index, "status"] == "success"].sum()),
    ).reset_index()
    daily["success_rate_pct"] = (daily.successes / daily.attempts * 100).round(2)
    return daily


if __name__ == "__main__":
    import database
    conn = database.build_database(verbose=False)
    print(overall_funnel(conn).to_string(index=False))
