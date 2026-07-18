"""
incident_detector.py
---------------------
Detects real deviations by scanning each KPI's daily/weekly time series for
the window that deviates most from the rest of history (for look-back
analysis of the whole post-launch period), or comparing the most recent
period to the prior one (for metrics where the current trend is what
matters, e.g. this month's revenue). Every detected problem carries: metric,
baseline value, window value, % change, a z-score, severity, and a SQL hint
to pull the exact raw rows for manual verification.

Severity thresholds (stated explicitly, not hidden):
  CRITICAL: |change| >= 40%  AND z-score >= 1.5
  HIGH:     25% <= |change| < 40%
  MEDIUM:   12% <= |change| < 25%
  LOW:      5%  <= |change| < 12%
  (below 5%, or z-score < 1.5, is treated as noise and not reported)
"""
import pandas as pd
import numpy as np
from dataclasses import dataclass
from typing import Optional

import funnel_analysis as fa


@dataclass
class Problem:
    problem: str
    evidence: str
    affected_kpi: str
    business_impact: str
    recommended_fix: str
    severity: str
    pct_change: float
    baseline_value: float
    recent_value: float
    trace_hint: str


def _severity(pct_change_abs: float, z_abs: float = None) -> Optional[str]:
    if z_abs is not None and z_abs < 1.5:
        return None
    if pct_change_abs >= 40:
        return "Critical"
    if pct_change_abs >= 25:
        return "High"
    if pct_change_abs >= 12:
        return "Medium"
    if pct_change_abs >= 5:
        return "Low"
    return None


def _worst_window(daily_df: pd.DataFrame, date_col: str, value_col: str,
                   window_days: int = 8, harmful_direction: str = "either"):
    """Scans the entire series with a sliding window and returns the window
    whose mean deviates most (z-score) from the rest of the series. Finds
    anomalies anywhere in history — appropriate for a post-launch look-back.

    Returns (baseline_mean, window_mean, pct_change, (start_date, end_date), z_score)
    or Nones if there isn't enough data.
    """
    d = daily_df.copy()
    d[date_col] = pd.to_datetime(d[date_col])
    d = d.sort_values(date_col).reset_index(drop=True)
    n = len(d)
    if n < window_days * 3:
        return None, None, None, (None, None), None

    best = None
    for start in range(0, n - window_days + 1):
        window = d.iloc[start:start + window_days]
        w_mean = window[value_col].mean()
        rest = pd.concat([d.iloc[:start], d.iloc[start + window_days:]])[value_col]
        if len(rest) < window_days:
            continue
        rest_mean = rest.mean()
        rest_std = rest.std(ddof=0) or 1e-9
        z = (w_mean - rest_mean) / rest_std
        if harmful_direction == "down" and z >= 0:
            continue
        if harmful_direction == "up" and z <= 0:
            continue
        if best is None or abs(z) > abs(best[0]):
            best = (z, start, w_mean, rest_mean)

    if best is None:
        return None, None, None, (None, None), None

    z, start, w_mean, rest_mean = best
    window = d.iloc[start:start + window_days]
    pct_change = (w_mean - rest_mean) / abs(rest_mean) * 100 if rest_mean else np.nan
    date_range = (window[date_col].min().date(), window[date_col].max().date())
    return rest_mean, w_mean, pct_change, date_range, z


def _window_compare(daily_df: pd.DataFrame, date_col: str, value_col: str,
                     recent_days: int = 30, baseline_days: int = 30):
    """Recent-vs-prior-period comparison, for metrics where the current
    trend (not historical anomalies) is what matters, e.g. this month's
    revenue vs last month's."""
    d = daily_df.copy()
    d[date_col] = pd.to_datetime(d[date_col])
    d = d.sort_values(date_col)
    max_date = d[date_col].max()
    recent = d[d[date_col] > max_date - pd.Timedelta(days=recent_days)]
    baseline_start = max_date - pd.Timedelta(days=recent_days + baseline_days)
    baseline_end = max_date - pd.Timedelta(days=recent_days)
    baseline = d[(d[date_col] > baseline_start) & (d[date_col] <= baseline_end)]
    if baseline.empty or recent.empty:
        return None, None, None, (None, None)
    baseline_mean = baseline[value_col].mean()
    recent_mean = recent[value_col].mean()
    pct_change = (recent_mean - baseline_mean) / abs(baseline_mean) * 100 if baseline_mean else np.nan
    return baseline_mean, recent_mean, pct_change, (recent[date_col].min().date(), recent[date_col].max().date())


def detect_all(conn) -> list:
    problems = []

    # 1. Bounce rate — scan whole history for the worst spike
    daily_sessions = fa.daily_bounce_and_duration(conn)
    b_base, b_win, b_pct, window, b_z = _worst_window(daily_sessions, "date", "bounce_rate_pct", harmful_direction="up")
    if b_pct is not None and b_pct > 0:
        sev = _severity(abs(b_pct), abs(b_z))
        if sev:
            problems.append(Problem(
                problem="Bounce rate spiked sharply in a specific window",
                evidence=f"Bounce rate averaged {b_base:.1f}% across the rest of the launch period but {b_win:.1f}% "
                         f"during {window[0]} to {window[1]} (z={b_z:.1f}), a {b_pct:+.1f}% deviation.",
                affected_kpi="bounce_rate_pct",
                business_impact="Fewer engaged sessions in that window means fewer applications and less job-search activity feeding the funnel.",
                recommended_fix="Check front-end deploys / page-load times around that window; likely a performance regression.",
                severity=sev, pct_change=round(b_pct, 1), baseline_value=round(b_base, 2), recent_value=round(b_win, 2),
                trace_hint=f"SELECT * FROM sessions WHERE date BETWEEN '{window[0]}' AND '{window[1]}'",
            ))

    # 2. Session duration — scan whole history
    d_base, d_win, d_pct, window2, d_z = _worst_window(daily_sessions, "date", "avg_duration_seconds", harmful_direction="down")
    if d_pct is not None and d_pct < 0:
        sev = _severity(abs(d_pct), abs(d_z))
        if sev:
            problems.append(Problem(
                problem="Average session duration dropped sharply in a specific window",
                evidence=f"Avg session duration averaged {d_base:.1f}s across the rest of the period vs {d_win:.1f}s "
                         f"during {window2[0]} to {window2[1]} (z={d_z:.1f}), a {d_pct:+.1f}% deviation.",
                affected_kpi="avg_session_duration_seconds",
                business_impact="Shorter sessions in that window correlate with less job browsing and fewer applications per visit.",
                recommended_fix="Correlate with the bounce-rate finding above; investigate the same window for a shared root cause.",
                severity=sev, pct_change=round(d_pct, 1), baseline_value=round(d_base, 2), recent_value=round(d_win, 2),
                trace_hint=f"SELECT * FROM sessions WHERE date BETWEEN '{window2[0]}' AND '{window2[1]}'",
            ))

    # 3. Payment success rate — scan whole history for the worst outage window
    daily_pay = fa.daily_payment_success(conn)
    p_base, p_win, p_pct, window3, p_z = _worst_window(daily_pay, "date", "success_rate_pct", window_days=8, harmful_direction="down")
    if p_pct is not None and p_pct < 0:
        sev = _severity(abs(p_pct), abs(p_z))
        if sev:
            problems.append(Problem(
                problem="Payment success rate collapsed in a specific window",
                evidence=f"Payment success rate averaged {p_base:.1f}% across the rest of the period vs {p_win:.1f}% "
                         f"during {window3[0]} to {window3[1]} (z={p_z:.1f}), a {p_pct:+.1f}% deviation.",
                affected_kpi="payment_success_rate",
                business_impact="Every failed placement-fee charge in that window is direct lost revenue unless successfully retried.",
                recommended_fix="Pull gateway logs for that window; check for a specific error code cluster (timeout vs decline vs outage).",
                severity=sev, pct_change=round(p_pct, 1), baseline_value=round(p_base, 2), recent_value=round(p_win, 2),
                trace_hint=f"SELECT * FROM payments WHERE date BETWEEN '{window3[0]}' AND '{window3[1]}' AND status='failed'",
            ))

    # 4. Revenue trend — last 30d vs prior 30d (current-trend comparison, not a historical scan)
    daily_pay2 = daily_pay.copy()
    daily_pay2["date"] = pd.to_datetime(daily_pay2["date"])
    max_date = daily_pay2["date"].max()
    last30 = daily_pay2[daily_pay2["date"] > max_date - pd.Timedelta(days=29)]["revenue"].sum()
    prior30 = daily_pay2[(daily_pay2["date"] <= max_date - pd.Timedelta(days=29)) &
                         (daily_pay2["date"] > max_date - pd.Timedelta(days=59))]["revenue"].sum()
    if prior30 and prior30 > 0:
        rev_pct = (last30 - prior30) / prior30 * 100
        if rev_pct < 0:
            sev = _severity(abs(rev_pct))
            if sev:
                problems.append(Problem(
                    problem="Revenue declined month-over-month",
                    evidence=f"Successful payment revenue was {prior30:,.0f} in the prior 30 days vs {last30:,.0f} in the last 30 days, "
                             f"a {rev_pct:+.1f}% change.",
                    affected_kpi="revenue_last_30d",
                    business_impact="Direct top-line impact; compounds if driven by falling acceptance/payment stages upstream.",
                    recommended_fix="Decompose into volume vs success-rate vs avg-fee drivers before deciding on a fix.",
                    severity=sev, pct_change=round(rev_pct, 1), baseline_value=round(prior30, 2), recent_value=round(last30, 2),
                    trace_hint=f"SELECT * FROM payments WHERE date > date('{max_date.date()}', '-29 days')",
                ))

    # 5. Interview -> Offer conversion collapse (scan whole history, weekly buckets)
    weekly_conv = fa.weekly_stage_conversion(conn, "interview", ["offer", "accepted"], also_reached_from_stage=["rejected"])
    weekly_conv = weekly_conv[weekly_conv.reached_from_stage >= 15]  # drop low-volume weeks (noisy conversion %, not signal)
    if len(weekly_conv) >= 6:
        weekly_conv = weekly_conv.sort_values("week").reset_index(drop=True)
        weekly_conv["week"] = pd.to_datetime(weekly_conv["week"])
        c_base, c_win, c_pct, cwindow, c_z = _worst_window(
            weekly_conv, "week", "conversion_pct", window_days=3, harmful_direction="down")
        if c_pct is not None and c_pct < 0:
            sev = _severity(abs(c_pct), abs(c_z))
            if sev:
                problems.append(Problem(
                    problem="Interview-to-offer conversion collapsed in a specific window",
                    evidence=f"Interview->offer conversion averaged {c_base:.1f}% across the rest of the launch period vs {c_win:.1f}% "
                             f"during the weeks of {cwindow[0]} to {cwindow[1]} (z={c_z:.1f}), a {c_pct:+.1f}% deviation.",
                    affected_kpi="offer_acceptance_rate / funnel conversion",
                    business_impact="Fewer offers means fewer acceptances and fewer placement-fee payments downstream — upstream of the revenue metric above.",
                    recommended_fix="Audit the employer-side offer-approval workflow for a regression around the start of this window; check employer-facing deploys from that period.",
                    severity=sev, pct_change=round(c_pct, 1), baseline_value=round(c_base, 2), recent_value=round(c_win, 2),
                    trace_hint=f"SELECT * FROM applications WHERE stage='interview' AND stage_date BETWEEN '{cwindow[0]}' AND '{cwindow[1]}'",
                ))

    # 6. Job fill rate by category (identifies weakest category, not just overall)
    jobs = pd.read_sql_query("SELECT * FROM jobs WHERE status != 'open'", conn)
    if not jobs.empty:
        by_cat = jobs.groupby("category").apply(
            lambda g: pd.Series({"fill_rate": round(100 * (g.status == "filled").mean(), 1), "n": len(g)})
        ).reset_index()
        by_cat = by_cat[by_cat.n >= 20]
        if not by_cat.empty:
            overall_fill = round(100 * (jobs.status == "filled").mean(), 1)
            worst = by_cat.sort_values("fill_rate").iloc[0]
            gap_pct = (worst["fill_rate"] - overall_fill) / overall_fill * 100 if overall_fill else 0
            if gap_pct < 0:
                sev = _severity(abs(gap_pct))
                if sev:
                    problems.append(Problem(
                        problem=f"Job fill rate is weakest in {worst['category']}",
                        evidence=f"Overall job fill rate is {overall_fill:.1f}%, but {worst['category']} fills at {worst['fill_rate']:.1f}% "
                                 f"(n={int(worst['n'])} closed jobs), a {gap_pct:+.1f}% gap vs overall.",
                        affected_kpi="job_fill_rate (by category)",
                        business_impact="Employers posting in this category see worse marketplace liquidity, risking churn on the employer side.",
                        recommended_fix="Investigate candidate supply/matching quality specifically for this category before broad fixes.",
                        severity=sev, pct_change=round(gap_pct, 1), baseline_value=overall_fill, recent_value=round(worst["fill_rate"], 1),
                        trace_hint=f"SELECT * FROM jobs WHERE category='{worst['category']}' AND status != 'open'",
                    ))

    severity_order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    problems.sort(key=lambda p: (severity_order[p.severity], -abs(p.pct_change)))
    return problems


if __name__ == "__main__":
    import database
    conn = database.build_database(verbose=False)
    for p in detect_all(conn):
        print(f"[{p.severity}] {p.problem} ({p.pct_change:+.1f}%)")
