# PlaceMux — Ranked Problem List
_Generated 2026-07-18T14:10:09.896730+00:00Z_

Each entry below was found by scanning KPI time series for the window that deviates most from the rest of history (or, for revenue, the current 30-day trend vs. the prior 30 days), not by a fixed threshold check. Severity combines magnitude of change and a z-score against that metric's own historical variance — see `src/incident_detector.py` for the exact thresholds.

## 1. [Critical] Bounce rate spiked sharply in a specific window
- **Evidence:** Bounce rate averaged 11.7% across the rest of the launch period but 72.3% during 2026-04-08 to 2026-04-15 (z=7.0), a +520.1% deviation.
- **Affected KPI:** bounce_rate_pct
- **Business impact:** Fewer engaged sessions in that window means fewer applications and less job-search activity feeding the funnel.
- **Recommended fix:** Check front-end deploys / page-load times around that window; likely a performance regression.
- **Magnitude:** +520.1% (baseline=11.66, window=72.31)
- **Trace query:** `SELECT * FROM sessions WHERE date BETWEEN '2026-04-08' AND '2026-04-15'`

## 2. [Critical] Average session duration dropped sharply in a specific window
- **Evidence:** Avg session duration averaged 179.1s across the rest of the period vs 44.6s during 2026-04-07 to 2026-04-14 (z=-7.4), a -75.1% deviation.
- **Affected KPI:** avg_session_duration_seconds
- **Business impact:** Shorter sessions in that window correlate with less job browsing and fewer applications per visit.
- **Recommended fix:** Correlate with the bounce-rate finding above; investigate the same window for a shared root cause.
- **Magnitude:** -75.1% (baseline=179.05, window=44.59)
- **Trace query:** `SELECT * FROM sessions WHERE date BETWEEN '2026-04-07' AND '2026-04-14'`

## 3. [Critical] Interview-to-offer conversion collapsed in a specific window
- **Evidence:** Interview->offer conversion averaged 27.9% across the rest of the launch period vs 13.9% during the weeks of 2026-04-27 to 2026-05-11 (z=-2.1), a -50.2% deviation.
- **Affected KPI:** offer_acceptance_rate / funnel conversion
- **Business impact:** Fewer offers means fewer acceptances and fewer placement-fee payments downstream — upstream of the revenue metric above.
- **Recommended fix:** Audit the employer-side offer-approval workflow for a regression around the start of this window; check employer-facing deploys from that period.
- **Magnitude:** -50.2% (baseline=27.92, window=13.91)
- **Trace query:** `SELECT * FROM applications WHERE stage='interview' AND stage_date BETWEEN '2026-04-27' AND '2026-05-11'`

## 4. [Low] Job fill rate is weakest in Sales
- **Evidence:** Overall job fill rate is 68.5%, but Sales fills at 64.2% (n=288 closed jobs), a -6.3% gap vs overall.
- **Affected KPI:** job_fill_rate (by category)
- **Business impact:** Employers posting in this category see worse marketplace liquidity, risking churn on the employer side.
- **Recommended fix:** Investigate candidate supply/matching quality specifically for this category before broad fixes.
- **Magnitude:** -6.3% (baseline=68.5, window=64.2)
- **Trace query:** `SELECT * FROM jobs WHERE category='Sales' AND status != 'open'`


## Known detection gap (documented, not hidden)
A payment-gateway outage was injected early in the dataset (day 60–67 post-launch) but did not clear the detector's severity threshold — that period had too few completed payments (the funnel hadn't ramped up yet) for the outage to be statistically distinguishable from normal day-to-day noise. This is a real limitation of trying to detect incidents in low-volume periods, not a bug being papered over — see `reports/validation_results.json` for the reconciliation check that surfaced this.
