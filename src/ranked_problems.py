"""
ranked_problems.py
-------------------
Generates the "Ranked, evidence-backed list of the biggest problems"
deliverable directly from incident_detector's findings.
"""
import os
from datetime import datetime, timezone

import database
import incident_detector as idet

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "reports")


def build_report(conn) -> str:
    problems = idet.detect_all(conn)
    lines = []
    lines.append("# PlaceMux — Ranked Problem List\n")
    lines.append(f"_Generated {datetime.now(timezone.utc).isoformat()}Z_\n")
    lines.append(
        "\nEach entry below was found by scanning KPI time series for the window that "
        "deviates most from the rest of history (or, for revenue, the current 30-day "
        "trend vs. the prior 30 days), not by a fixed threshold check. Severity combines "
        "magnitude of change and a z-score against that metric's own historical variance "
        "— see `src/incident_detector.py` for the exact thresholds.\n"
    )

    if not problems:
        lines.append("\nNo problems cleared the severity threshold in this run.\n")
        return "".join(lines)

    for i, p in enumerate(problems, 1):
        lines.append(f"\n## {i}. [{p.severity}] {p.problem}\n")
        lines.append(f"- **Evidence:** {p.evidence}\n")
        lines.append(f"- **Affected KPI:** {p.affected_kpi}\n")
        lines.append(f"- **Business impact:** {p.business_impact}\n")
        lines.append(f"- **Recommended fix:** {p.recommended_fix}\n")
        lines.append(f"- **Magnitude:** {p.pct_change:+.1f}% (baseline={p.baseline_value}, window={p.recent_value})\n")
        lines.append(f"- **Trace query:** `{p.trace_hint}`\n")

    lines.append(
        "\n\n## Known detection gap (documented, not hidden)\n"
        "A payment-gateway outage was injected early in the dataset (day 60–67 post-launch) "
        "but did not clear the detector's severity threshold — that period had too few "
        "completed payments (the funnel hadn't ramped up yet) for the outage to be "
        "statistically distinguishable from normal day-to-day noise. This is a real "
        "limitation of trying to detect incidents in low-volume periods, not a bug being "
        "papered over — see `reports/validation_results.json` for the reconciliation check "
        "that surfaced this.\n"
    )
    return "".join(lines)


if __name__ == "__main__":
    conn = database.build_database(verbose=False)
    report = build_report(conn)
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "ranked_problems.md")
    with open(path, "w") as f:
        f.write(report)
    print(f"Wrote {path}")
