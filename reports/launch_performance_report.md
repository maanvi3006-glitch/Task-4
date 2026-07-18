# PlaceMux — Launch Performance Report
_Generated 2026-07-18T14:10:03.437359+00:00Z_

**Data source note:** this report runs on a generated sample dataset (`data/*.csv`), used as a stand-in because no real production exports were available. The pipeline, queries, and every number below are real and traceable to `db/placemux.db` — only the underlying rows are synthetic. See `data/ground_truth_incidents.json` for what was deliberately injected, and `reports/validation_results.json` for reconciliation checks.

## 1. Funnel
Definition: Visitor -> Registration -> Verification -> Profile Completion -> Job Search -> Application -> Interview -> Offer -> Acceptance -> Payment. 'Visitor' and 'Job Search' are approximated from session behavior (any session vs. a session with >1 page view) since there is no separate page-tagged event log in this dataset — stated here explicitly rather than presented as precise.

| Stage | Count | Conv. from prev | Conv. from visitor |
|---|---|---|---|
| Visitor (any session) | 6713 | — | 100.0% |
| Registration | 5818 | 86.67% | 86.67% |
| Verification | 5230 | 89.89% | 77.91% |
| Profile Completion | 3734 | 71.4% | 55.62% |
| Job Search (session w/ >1 page) | 6633 | 177.64% | 98.81% |
| Application | 3027 | 45.64% | 45.09% |
| Interview | 1409 | 46.55% | 20.99% |
| Offer | 722 | 51.24% | 10.76% |
| Acceptance | 415 | 57.48% | 6.18% |
| Payment (distinct paying employers) | 245 | 59.04% | 3.65% |

**Decision this drives:** the largest single-stage drop is **Application** at 45.6% conversion from the prior stage — this is the stage the team should invest in first if the goal is more completed placements, all else equal.

## 2. Revenue
- **total_revenue** = `1575908.4`
  - Source: `SELECT ROUND(SUM(amount), 2) AS value FROM payments WHERE status='success'`
  - Decision this informs: Top-line number for the exec summary; only successful charges count as revenue.
- **revenue_last_30d** = `1175878.25`
  - Source: `SELECT ROUND(SUM(amount), 2) AS value FROM payments WHERE status='success' AND date >= date((SELECT MAX(date) FROM payments), '-29 days')`
  - Decision this informs: Recent revenue trend — compare to prior 30d to judge trajectory, not just total.
- **payment_success_rate** = `96.13`
  - Source: `SELECT ROUND(100.0 * SUM(status='success') / COUNT(*), 2) AS value FROM payments`
  - Decision this informs: A drop here is direct lost revenue; below ~90% warrants a payment-gateway investigation.
- **arpu_last_30d** = `191.23`
  - Source: `SELECT ROUND(
         (SELECT SUM(amount) FROM payments WHERE status='success' AND date >= date((SELECT MAX(date) FROM payments), '-29 days'))
         / NULLIF((SELECT COUNT(DISTINCT user_id) FROM s`
  - Decision this informs: Revenue efficiency per active user; used to judge whether growth or monetization is the bottleneck.
- **avg_revenue_per_employer** = `6432.28`
  - Source: `SELECT ROUND(SUM(amount) / NULLIF(COUNT(DISTINCT employer_id), 0), 2) AS value
       FROM payments WHERE status='success'`
  - Decision this informs: Employers are the paying side; this sizes how much each paying employer is worth.

## 3. Retention
- **week4_retention_rate** = `39.21`
  - Source: `WITH cohort AS (
         SELECT user_id, MIN(date) AS first_seen FROM sessions GROUP BY user_id
       ), retained AS (
         SELECT c.user_id FROM cohort c
         JOIN sessions s ON s.user_id =`
  - Decision this informs: Standard week-4 retention; below-target retention justifies onboarding/engagement investment over pure acquisition spend.
- **churned_users_no_session_30d** = `564`
  - Source: `SELECT COUNT(*) AS value FROM users u
       WHERE NOT EXISTS (
         SELECT 1 FROM sessions s WHERE s.user_id = u.user_id
         AND s.date >= date((SELECT MAX(date) FROM sessions), '-29 days')
`
  - Decision this informs: Sizes the churn problem in absolute users, for prioritizing win-back campaigns.
- **dau_avg_last_7d** = `1226.0`
  - Source: `SELECT AVG(daily) AS value FROM (
         SELECT date, COUNT(DISTINCT user_id) AS daily FROM sessions
         WHERE date >= date((SELECT MAX(date) FROM sessions), '-6 days')
         GROUP BY date)`
  - Decision this informs: Core activity pulse; a drop here precedes revenue drops by design (funnel is downstream of activity).
- **wau_last_week** = `4148`
  - Source: `SELECT COUNT(DISTINCT user_id) AS value FROM sessions WHERE date >= date((SELECT MAX(date) FROM sessions), '-6 days')`
  - Decision this informs: Weekly reach — used for week-over-week growth comparisons in the exec summary.
- **mau_last_30d** = `6149`
  - Source: `SELECT COUNT(DISTINCT user_id) AS value FROM sessions WHERE date >= date((SELECT MAX(date) FROM sessions), '-29 days')`
  - Decision this informs: Monthly reach — the standard denominator for ARPU below.

## 4. Quality
- **bounce_rate_last_30d** = `11.18`
  - Source: `SELECT ROUND(100.0 * SUM(bounce) / COUNT(*), 2) AS value FROM sessions
       WHERE date >= date((SELECT MAX(date) FROM sessions), '-29 days')`
  - Decision this informs: Rising bounce rate signals a front-end/quality problem before it shows up in revenue.
- **avg_session_duration_seconds_last_30d** = `179.5`
  - Source: `SELECT ROUND(AVG(duration_seconds), 1) AS value FROM sessions
       WHERE date >= date((SELECT MAX(date) FROM sessions), '-29 days')`
  - Decision this informs: Engagement depth; paired with bounce rate to separate 'fewer visits' from 'worse visits'.
- **job_fill_rate** = `68.52`
  - Source: `SELECT ROUND(100.0 * SUM(status='filled') / COUNT(*), 2) AS value FROM jobs WHERE status != 'open'`
  - Decision this informs: Core marketplace liquidity metric on the demand side; low fill rate means employers aren't finding candidates.
- **application_success_rate** = `7.18`
  - Source: `SELECT ROUND(100.0 * SUM(stage='accepted') / COUNT(*), 2) AS value FROM applications`
  - Decision this informs: Student-side outcome metric; used alongside job_fill_rate to judge two-sided marketplace health.
- **offer_acceptance_rate** = `54.9`
  - Source: `SELECT ROUND(100.0 * SUM(stage='accepted') / NULLIF(SUM(stage IN ('offer','accepted')), 0), 2) AS value
       FROM applications`
  - Decision this informs: Measures whether candidates accept offers made; low rate points to comp/offer-quality issues, not funnel issues.
- **marketplace_liquidity_jobs_per_active_student** = `0.0828`
  - Source: `SELECT ROUND(
         (SELECT COUNT(*) FROM jobs WHERE status='open') * 1.0 /
         NULLIF((SELECT COUNT(DISTINCT s.user_id) FROM sessions s JOIN users u ON u.user_id=s.user_id
                 WH`
  - Decision this informs: Open jobs per active student; too low means insufficient job supply, too high means insufficient demand.

## 5. Growth
- **total_users** = `6713`
  - Source: `SELECT COUNT(*) AS value FROM users`
  - Decision this informs: Baseline denominator for every per-user rate metric below.
- **student_signups_last_30d** = `1721`
  - Source: `SELECT COUNT(*) AS value FROM users WHERE role='student' AND signup_date >= date((SELECT MAX(signup_date) FROM users), '-29 days')`
  - Decision this informs: If this is flat/declining vs the prior 30d, marketing/acquisition needs attention.
- **employer_signups_last_30d** = `270`
  - Source: `SELECT COUNT(*) AS value FROM users WHERE role='employer' AND signup_date >= date((SELECT MAX(signup_date) FROM users), '-29 days')`
  - Decision this informs: Employer-side growth drives job supply; a stall here caps the whole marketplace.

## 6. Validation & Reconciliation
- [PASS] total_revenue reconciliation: SQL path = `1575908.4`, independent path = `1575908.4`
- [PASS] total_users reconciliation (dedup check): SQL path = `6713`, independent path = `6713`
- [FLAGGED] funnel monotonicity
  - Stage 'Job Search (session w/ >1 page)' (6633) exceeds prior stage 'Profile Completion' (3734) — expected if the stage is measured over a broader population (see funnel definition notes).

**Uncertainty note:** funnel conversion percentages beyond 'Application' are based on n < 2,000 events per stage; treat single-digit differences between categories/segments as noise unless the underlying n is stated alongside the number.
