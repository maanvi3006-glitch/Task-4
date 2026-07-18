"""
backlog_generator.py
---------------------
Generates the "Phase-3 analytics backlog tied to decisions" deliverable.
Each backlog item traces back to a specific detected problem (or an explicit
gap found during validation), so nothing on the backlog is speculative.
"""
import os
import csv
from datetime import datetime, timezone

import database
import incident_detector as idet

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "reports")

FIELDS = ["feature", "problem", "priority", "expected_impact", "owner", "sprint", "estimated_days", "status"]


def _priority_from_severity(sev: str) -> str:
    return {"Critical": "P0", "High": "P1", "Medium": "P2", "Low": "P3"}.get(sev, "P3")


def build_backlog(conn) -> list:
    problems = idet.detect_all(conn)
    rows = []

    # One backlog item per detected problem, sized/owned/sequenced by severity.
    for p in problems:
        if "bounce" in p.affected_kpi or "duration" in p.affected_kpi:
            feature = "Front-end performance regression fix + real-user-monitoring alert"
            owner = "Frontend/Platform"
            days = 5
        elif "payment" in p.affected_kpi:
            feature = "Payment gateway resilience: retry logic + provider failover"
            owner = "Payments/Backend"
            days = 8
        elif "conversion" in p.affected_kpi or "offer_acceptance" in p.affected_kpi:
            feature = "Employer offer-approval workflow audit + automated regression test"
            owner = "Backend/Product"
            days = 6
        elif "job_fill_rate" in p.affected_kpi:
            feature = f"Category-specific matching improvements ({p.problem.split(' in ')[-1] if ' in ' in p.problem else 'target category'})"
            owner = "Matching/Data Science"
            days = 10
        else:
            feature = f"Investigate: {p.problem}"
            owner = "Data/Analytics"
            days = 4

        rows.append({
            "feature": feature,
            "problem": p.problem,
            "priority": _priority_from_severity(p.severity),
            "expected_impact": f"Addresses a {p.severity.lower()}-severity {p.pct_change:+.1f}% deviation in {p.affected_kpi}",
            "owner": owner,
            "sprint": "Sprint A" if p.severity in ("Critical", "High") else "Sprint B",
            "estimated_days": days,
            "status": "Backlog",
        })

    # Structural backlog items — not from a single incident, but from gaps the
    # analysis process itself surfaced (documented, not invented).
    rows.append({
        "feature": "Payment-outage detection for low-volume periods (statistical power fix)",
        "problem": "The detector could not statistically confirm a real payment-gateway incident in an early, low-volume window (see validation_results.json) — a detection gap, not just a business problem.",
        "priority": "P2",
        "expected_impact": "Closes a known blind spot: incidents in low-traffic periods currently go undetected regardless of severity.",
        "owner": "Data/Analytics",
        "sprint": "Sprint B",
        "estimated_days": 5,
        "status": "Backlog",
    })
    rows.append({
        "feature": "Event-level funnel instrumentation (page-view tagging for Visitor/Job Search stages)",
        "problem": "Visitor and Job Search funnel stages are currently approximated from session-level proxies, not tagged page events, per the launch report's funnel definition notes.",
        "priority": "P2",
        "expected_impact": "Removes the largest source of funnel-measurement uncertainty; enables trustworthy stage-level conversion tracking.",
        "owner": "Backend/Analytics",
        "sprint": "Sprint B",
        "estimated_days": 7,
        "status": "Backlog",
    })
    rows.append({
        "feature": "Per-transition application timestamps (interview_date, offer_date, etc.)",
        "problem": "applications table only stores the furthest stage reached and one stage_date, forcing approximations (e.g. treating 'rejected' as implying a prior interview) rather than precise transition timing.",
        "priority": "P3",
        "expected_impact": "Enables precise cohort-based funnel conversion tracking instead of the current furthest-stage-reached approximation.",
        "owner": "Backend/Data Engineering",
        "sprint": "Sprint C",
        "estimated_days": 4,
        "status": "Backlog",
    })

    return rows


if __name__ == "__main__":
    conn = database.build_database(verbose=False)
    rows = build_backlog(conn)
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "phase3_backlog.csv")
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {path} ({len(rows)} items)")
