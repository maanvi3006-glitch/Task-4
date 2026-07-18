# PlaceMux — Post-Launch Health Analytics (Task 1)

A traceable Python analytics pipeline for the PlaceMux Phase-3 Task 1 brief:
a launch performance report, a ranked evidence-backed problem list, and a
Phase-3 analytics backlog — every number traceable back to a raw row.

## Why sample data, and why that's still a fair test

No real PlaceMux CSV exports were available, so `src/generate_sample_data.py`
builds a stand-in dataset shaped like real post-launch marketplace data
(students, employers, jobs, applications, payments, sessions), with **three
incidents deliberately injected** at known points in time (a front-end
latency regression, an employer offer-approval workflow bug, and an early
payment-gateway outage). Nothing else in the pipeline knows about these
injected incidents — `incident_detector.py` has to find them the same way
it would find real ones, purely from the numbers. `validation.py` then
checks the detector's findings against what was actually injected
(`data/ground_truth_incidents.json`), which is the only role that ground
truth plays: proving the detection logic works, not shaping the business
findings.

**Bottom line:** swap `data/*.csv` for real exports and nothing else changes
— same schema, same queries, same reports.

## Quick start

```bash
pip install -r requirements.txt
python src/main.py                    # full run: generates data, builds DB, writes all 3 deliverables
python src/main.py --no-regen         # reuse existing data/*.csv (e.g. if you dropped in real exports)
python src/main.py --trace users 42   # trace a specific row back to its source file/load
python src/main.py --demo-failure     # shows the pipeline failing loudly on bad input, not silently
```

Outputs land in `reports/`:
- `launch_performance_report.md` — funnel, revenue, retention, quality; every number with its SQL and the decision it drives
- `ranked_problems.md` — severity-ranked, evidence-backed problem list
- `phase3_backlog.csv` — backlog items, each tied to a specific detected problem
- `validation_results.json` — reconciliation + ground-truth detection check

## Architecture

```
placemux_analytics/
├── src/
│   ├── generate_sample_data.py   # builds data/*.csv with 3 injected incidents + ground truth
│   ├── database.py               # normalized SQLite schema, CSV loader, audit log, trace()
│   ├── metrics_engine.py         # every metric: value + source SQL + decision it drives
│   ├── funnel_analysis.py        # 10-stage funnel, weekly stage conversion, daily quality series
│   ├── incident_detector.py      # full-history + recent-vs-prior anomaly scanning, severity ranking
│   ├── validation.py             # independent-path reconciliation + ground-truth check
│   ├── launch_report.py          # writes launch_performance_report.md
│   ├── ranked_problems.py        # writes ranked_problems.md
│   ├── backlog_generator.py      # writes phase3_backlog.csv
│   └── main.py                   # orchestrates the full pipeline end-to-end
├── data/                         # CSVs (generated or real) + ground_truth_incidents.json
├── db/placemux.db                # SQLite database (built from data/)
└── reports/                      # the 3 deliverables + validation_results.json
```

## Database schema

```
users(user_id PK, role, signup_date, country, verified, profile_completed)
sessions(session_id PK, user_id FK, date, duration_seconds, pages_viewed, bounce)
jobs(job_id PK, employer_id FK->users, category, posted_date, closed_date, status)
applications(application_id PK, job_id FK, user_id FK, applied_date, stage, stage_date)
payments(payment_id PK, employer_id FK, application_id FK, date, amount, status)
audit_log(audit_id PK, loaded_at, source_file, row_count, checksum)
```

**Important schema note:** `applications.stage` records the *furthest stage
reached*, not a full event history — there's one row per application, one
current stage, one stage_date. This means `rejected` can only occur after
reaching the interview stage (confirmed against the generator logic), which
matters for any interview→offer conversion calculation: excluding
`rejected` from the denominator silently inflates the apparent conversion
rate toward 100%. `funnel_analysis.weekly_stage_conversion()` handles this
via `also_reached_from_stage`, and it's called out explicitly rather than
left to be found by accident. This is exactly the kind of thing a backlog
item exists to fix (see `phase3_backlog.csv`: per-transition timestamps).

## CSV format (what to drop in for real data)

| File | Required columns |
|---|---|
| `users.csv` | user_id, role (student/employer), signup_date, country, verified, profile_completed |
| `sessions.csv` | session_id, user_id, date, duration_seconds, pages_viewed, bounce |
| `jobs.csv` | job_id, employer_id, category, posted_date, closed_date, status (filled/expired/open) |
| `applications.csv` | application_id, job_id, user_id, applied_date, stage, stage_date |
| `payments.csv` | payment_id, employer_id, application_id, date, amount, status (success/failed) |

Drop real exports matching this shape into `data/`, run
`python src/main.py --no-regen`, and every downstream number recomputes
from real rows — no code changes needed.

## How incident detection works (and its documented limit)

For each KPI's daily/weekly time series, `_worst_window()` slides a window
across the *entire* history and finds the window whose mean deviates most
(z-score) from the rest of the series — this is a post-launch look-back, so
an incident can be anywhere in history, not just the last few days.
Revenue trend uses a simpler last-30-days-vs-prior-30-days comparison
instead, since that's genuinely about "what's the trend right now."

Severity requires **both** a magnitude threshold and z-score ≥ 1.5, to avoid
flagging noisy low-volume periods as incidents. This has a real, documented
consequence: an injected early payment-gateway outage (day 60–67
post-launch) sits in a period with too few completed payments for the drop
to be statistically distinguishable from noise, so it is **not** in the
ranked problem list — see the "Known detection gap" section of
`ranked_problems.md` and the `results` field in
`reports/validation_results.json`. This is stated as a limitation, not
silently dropped.

## Deployment notes

This is a batch/on-demand pipeline (`python src/main.py`), not a live
service — appropriate for a post-launch analysis exercise where the ask is
a demoable, traceable report, not 24/7 monitoring. To run this on a
schedule against a real warehouse: point `database.DATA_DIR` at exported
CSVs (or replace `load_all_csvs` with a direct warehouse query), and run
`main.py` from cron/Airflow. The audit_log table already tracks every load
for exactly this kind of scheduled operation.

## Future improvements (see `phase3_backlog.csv` for the full, prioritized list)

- Event-level funnel instrumentation (real page-tagging instead of session-based proxies for Visitor/Job Search stages)
- Per-transition application timestamps (interview_date, offer_date, etc.) instead of furthest-stage-reached
- Statistical-power fix for incident detection in low-volume periods
- Category-specific matching improvements for the weakest job category
"# Task-4" 
