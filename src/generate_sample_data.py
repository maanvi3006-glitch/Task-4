"""
generate_sample_data.py
-----------------------
Produces a stand-in dataset for PlaceMux (a student<->employer placement
marketplace) shaped like real post-launch production data.

IMPORTANT: This is clearly-labeled SAMPLE data, not a claim of real production
exports. It exists because no real CSVs were available. To make it a fair
stand-in for the traceability exercise the brief asks for, every "incident"
baked into this data is recorded in ground_truth_incidents.json so the
incident_detector's output can be checked against what was actually injected,
the same way you'd reconcile a metric against a source system.

Run: python src/generate_sample_data.py
Output: data/*.csv, data/ground_truth_incidents.json
"""
import numpy as np
import pandas as pd
import json
import os
from datetime import datetime, timedelta

RNG = np.random.default_rng(42)
DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
os.makedirs(DATA_DIR, exist_ok=True)

LAUNCH_DATE = datetime(2026, 1, 1)  # day 0 = launch
N_DAYS = 150                        # "today" = LAUNCH_DATE + 150 days
TODAY = LAUNCH_DATE + timedelta(days=N_DAYS)

COUNTRIES = ["IN", "US", "UK", "AE", "SG", "DE"]
CATEGORIES = ["Engineering", "Design", "Sales", "Marketing", "Operations", "Data"]

ground_truth = {"generated_at": TODAY.isoformat(), "incidents": []}


def day_date(d):
    return (LAUNCH_DATE + timedelta(days=int(d))).date().isoformat()


# ---------------------------------------------------------------------------
# 1. USERS  (students = job seekers, employers = companies hiring)
# ---------------------------------------------------------------------------
users = []
uid = 1

# Student signups: steady growth with weekly seasonality (lower on weekends)
for d in range(N_DAYS):
    dow = (LAUNCH_DATE + timedelta(days=d)).weekday()
    base = 18 + d * 0.35  # organic growth trend
    weekend_factor = 0.55 if dow >= 5 else 1.0
    n_signups = max(0, int(RNG.poisson(base * weekend_factor)))
    for _ in range(n_signups):
        verified = RNG.random() < 0.90
        profile_completed = verified and RNG.random() < 0.72
        users.append({
            "user_id": uid, "role": "student", "signup_date": day_date(d),
            "country": RNG.choice(COUNTRIES, p=[0.45, 0.15, 0.1, 0.1, 0.1, 0.1]),
            "verified": verified, "profile_completed": profile_completed,
        })
        uid += 1

# Employer signups: slower growth, no weekend effect (B2B)
for d in range(N_DAYS):
    base = 2.2 + d * 0.05
    n_signups = max(0, int(RNG.poisson(base)))
    for _ in range(n_signups):
        verified = RNG.random() < 0.95
        profile_completed = verified and RNG.random() < 0.80
        users.append({
            "user_id": uid, "role": "employer", "signup_date": day_date(d),
            "country": RNG.choice(COUNTRIES, p=[0.4, 0.2, 0.1, 0.1, 0.1, 0.1]),
            "verified": verified, "profile_completed": profile_completed,
        })
        uid += 1

users_df = pd.DataFrame(users)
employer_ids = users_df[users_df.role == "employer"].user_id.tolist()
student_ids = users_df[users_df.role == "student"].user_id.tolist()
users_df.to_csv(os.path.join(DATA_DIR, "users.csv"), index=False)

# ---------------------------------------------------------------------------
# 2. SESSIONS (with an injected incident: latency-driven bounce spike)
# ---------------------------------------------------------------------------
sessions = []
sid = 1
# INCIDENT #1: a CDN/latency regression days 95-104 raises bounce rate sharply
INCIDENT_1_START, INCIDENT_1_END = 95, 104
ground_truth["incidents"].append({
    "id": "INC-1", "type": "traffic_quality_drop",
    "window": [day_date(INCIDENT_1_START), day_date(INCIDENT_1_END)],
    "description": "Front-end latency regression spiked bounce rate and cut avg session duration",
})

for user in users_df.itertuples():
    signup_day = (datetime.fromisoformat(user.signup_date) - LAUNCH_DATE).days
    n_sessions = RNG.integers(1, 15)
    for _ in range(n_sessions):
        offset = RNG.integers(0, max(1, N_DAYS - signup_day))
        d = signup_day + offset
        if d >= N_DAYS:
            continue
        in_incident = INCIDENT_1_START <= d <= INCIDENT_1_END
        duration = RNG.normal(180, 60) if not in_incident else RNG.normal(45, 20)
        duration = max(3, duration)
        pages = max(1, int(RNG.normal(4.5, 2))) if not in_incident else max(1, int(RNG.normal(1.6, 0.8)))
        bounce = (duration < 15 or pages <= 1)
        sessions.append({
            "session_id": sid, "user_id": user.user_id, "date": day_date(d),
            "duration_seconds": round(duration, 1), "pages_viewed": pages,
            "bounce": bounce,
        })
        sid += 1

sessions_df = pd.DataFrame(sessions)
sessions_df.to_csv(os.path.join(DATA_DIR, "sessions.csv"), index=False)

# ---------------------------------------------------------------------------
# 3. JOBS
# ---------------------------------------------------------------------------
jobs = []
jid = 1
for emp in employer_ids:
    signup_day = (datetime.fromisoformat(
        users_df.loc[users_df.user_id == emp, "signup_date"].values[0]
    ) - LAUNCH_DATE).days
    n_jobs = RNG.integers(0, 6)
    for _ in range(n_jobs):
        post_day = signup_day + RNG.integers(0, max(1, N_DAYS - signup_day))
        if post_day >= N_DAYS:
            continue
        category = RNG.choice(CATEGORIES)
        fill_time = RNG.integers(7, 45)
        close_day = min(N_DAYS - 1, post_day + fill_time)
        status = RNG.choice(["filled", "expired", "open"], p=[0.55, 0.25, 0.20])
        jobs.append({
            "job_id": jid, "employer_id": emp, "category": category,
            "posted_date": day_date(post_day),
            "closed_date": day_date(close_day) if status != "open" else None,
            "status": status,
        })
        jid += 1

jobs_df = pd.DataFrame(jobs)
jobs_df.to_csv(os.path.join(DATA_DIR, "jobs.csv"), index=False)

# ---------------------------------------------------------------------------
# 4. APPLICATIONS (funnel: applied -> interview -> offer -> accepted/rejected)
#    INCIDENT #2: interview->offer conversion collapses days 110-130
#    (simulating an employer-side engagement / offer-approval workflow bug)
# ---------------------------------------------------------------------------
INCIDENT_2_START, INCIDENT_2_END = 110, 130
ground_truth["incidents"].append({
    "id": "INC-2", "type": "funnel_conversion_drop",
    "window": [day_date(INCIDENT_2_START), day_date(INCIDENT_2_END)],
    "description": "Interview-to-offer conversion collapsed, consistent with the employer offer-approval workflow bug shipped day 110",
})

applications = []
aid = 1
open_jobs = jobs_df.copy()
for stu in student_ids:
    signup_day = (datetime.fromisoformat(
        users_df.loc[users_df.user_id == stu, "signup_date"].values[0]
    ) - LAUNCH_DATE).days
    if RNG.random() > 0.6:  # not every student applies
        continue
    n_apps = RNG.integers(1, 5)
    candidate_jobs = open_jobs[
        pd.to_datetime(open_jobs.posted_date) >= (LAUNCH_DATE + timedelta(days=signup_day))
    ]
    if candidate_jobs.empty:
        continue
    chosen = candidate_jobs.sample(min(n_apps, len(candidate_jobs)), random_state=int(stu) % (2**32 - 1))
    for job in chosen.itertuples():
        applied_day = (datetime.fromisoformat(job.posted_date) - LAUNCH_DATE).days + RNG.integers(0, 10)
        if applied_day >= N_DAYS:
            continue
        p_interview = 0.55
        got_interview = RNG.random() < p_interview
        stage = "applied"
        stage_day = applied_day
        offer_day = None
        if got_interview:
            stage = "interview"
            stage_day = applied_day + RNG.integers(2, 10)
            if stage_day < N_DAYS:
                in_incident = INCIDENT_2_START <= stage_day <= INCIDENT_2_END
                p_offer = 0.10 if in_incident else 0.40  # collapse during incident
                if RNG.random() < p_offer:
                    stage = "offer"
                    offer_day = stage_day + RNG.integers(1, 7)
                    stage_day = offer_day
                    if stage_day < N_DAYS and RNG.random() < 0.75:
                        stage = "accepted"
                        stage_day = stage_day + RNG.integers(0, 5)
                else:
                    stage = "rejected"
        applications.append({
            "application_id": aid, "job_id": job.job_id, "user_id": stu,
            "applied_date": day_date(min(applied_day, N_DAYS - 1)),
            "stage": stage,
            "stage_date": day_date(min(stage_day, N_DAYS - 1)),
        })
        aid += 1

applications_df = pd.DataFrame(applications)
applications_df.to_csv(os.path.join(DATA_DIR, "applications.csv"), index=False)

# ---------------------------------------------------------------------------
# 5. PAYMENTS (placement fee charged to employer on accepted hire)
#    INCIDENT #3: payment gateway outage days 60-67 spikes failure rate
# ---------------------------------------------------------------------------
INCIDENT_3_START, INCIDENT_3_END = 60, 67
ground_truth["incidents"].append({
    "id": "INC-3", "type": "payment_failure_spike",
    "window": [day_date(INCIDENT_3_START), day_date(INCIDENT_3_END)],
    "description": "Payment gateway outage spiked placement-fee failure rate and dented revenue for the week",
})

payments = []
pid = 1
accepted = applications_df[applications_df.stage == "accepted"]
for row in accepted.itertuples():
    pay_day = (datetime.fromisoformat(row.stage_date) - LAUNCH_DATE).days + RNG.integers(0, 5)
    if pay_day >= N_DAYS:
        continue
    employer_id = jobs_df.loc[jobs_df.job_id == row.job_id, "employer_id"].values[0]
    in_incident = INCIDENT_3_START <= pay_day <= INCIDENT_3_END
    fail_prob = 0.35 if in_incident else 0.04
    status = "failed" if RNG.random() < fail_prob else "success"
    amount = round(RNG.normal(4500, 900), 2)
    payments.append({
        "payment_id": pid, "employer_id": employer_id, "application_id": row.application_id,
        "date": day_date(pay_day), "amount": max(500, amount), "status": status,
    })
    pid += 1
    # failed payments get one retry a few days later
    if status == "failed" and RNG.random() < 0.5:
        retry_day = min(N_DAYS - 1, pay_day + RNG.integers(1, 4))
        retry_success = RNG.random() > (0.35 if INCIDENT_3_START <= retry_day <= INCIDENT_3_END else 0.05)
        payments.append({
            "payment_id": pid, "employer_id": employer_id, "application_id": row.application_id,
            "date": day_date(retry_day), "amount": max(500, amount),
            "status": "success" if retry_success else "failed",
        })
        pid += 1

payments_df = pd.DataFrame(payments)
payments_df.to_csv(os.path.join(DATA_DIR, "payments.csv"), index=False)

# ---------------------------------------------------------------------------
# Save ground truth (used only for validation / reconciliation, never fed to
# the detector directly)
# ---------------------------------------------------------------------------
with open(os.path.join(DATA_DIR, "ground_truth_incidents.json"), "w") as f:
    json.dump(ground_truth, f, indent=2)

print(f"users={len(users_df)} sessions={len(sessions_df)} jobs={len(jobs_df)} "
      f"applications={len(applications_df)} payments={len(payments_df)}")
print(f"Data spans {day_date(0)} to {day_date(N_DAYS-1)} ('today' = {TODAY.date().isoformat()})")
print("3 incidents injected — see data/ground_truth_incidents.json")
