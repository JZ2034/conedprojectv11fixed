"""Benchmark statistics and context-marker documentation.

This module is intentionally deterministic: it does not call AI or the web.
It gives the UI, Excel export, and AI prompts a shared definition of peer
spread, leader outperformance, and evidence/context markers.
"""

from __future__ import annotations

from math import sqrt
from statistics import median
from typing import Any, Iterable, Optional

from .models import DataPoint
from .metric_intelligence import metric_context


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        v = float(value)
        if v != v:  # NaN
            return None
        return v
    except (TypeError, ValueError):
        return None


def _pct(num: Optional[float], denom: Optional[float]) -> Optional[float]:
    if num is None or denom in (None, 0):
        return None
    return (num / denom) * 100.0


def _variance(values: list[float]) -> Optional[float]:
    if len(values) < 2:
        return None
    avg = sum(values) / len(values)
    return sum((v - avg) ** 2 for v in values) / len(values)


def compute_peer_spread(
    datapoints: Iterable[DataPoint],
    *,
    focus_company: str = "Con Edison",
) -> list[dict[str, Any]]:
    """Return one spread/statistics row per metric.

    The calculations are direction-aware.  For lower-is-better metrics such as
    SAIFI, SAIDI, complaints, and emissions, the leader is the *minimum* value;
    for higher-is-better metrics such as community investment and foundation
    giving, the leader is the *maximum* value.

    ``top_vs_average_pct`` always means how much the leader outperforms the
    peer-group average in the favorable direction.  Example: if lower is better
    and the group average SAIFI is 1.50 while the leader is 0.90, the leader is
    40% better than average.
    """
    by_metric: dict[str, list[tuple[str, float, DataPoint]]] = {}
    metric_order: list[str] = []

    for dp in datapoints:
        if dp.metric not in metric_order:
            metric_order.append(dp.metric)
        v = _safe_float(dp.value) if dp.ok else None
        if v is None:
            continue
        by_metric.setdefault(dp.metric, []).append((dp.company, v, dp))

    rows: list[dict[str, Any]] = []
    focus_lower = focus_company.lower()

    for metric in metric_order:
        ctx = metric_context(metric)
        values = by_metric.get(metric, [])
        label = str(ctx.get("label") or metric)
        unit = str(ctx.get("unit") or "")
        lower_better = bool(ctx.get("lower_is_better", False))
        direction = str(ctx.get("direction") or ("lower is better" if lower_better else "higher is better"))
        direction_reason = str(ctx.get("direction_reason") or "")

        if not values:
            rows.append({
                "metric": metric,
                "metric_label": label,
                "unit": unit,
                "direction": direction,
                "direction_reason": direction_reason,
                "n": 0,
                "leader_company": None,
                "leader_value": None,
                "laggard_company": None,
                "laggard_value": None,
                "average": None,
                "median": None,
                "min": None,
                "max": None,
                "range": None,
                "variance": None,
                "std_dev": None,
                "coefficient_of_variation": None,
                "top_vs_average_pct": None,
                "focus_value": None,
                "focus_vs_average_pct": None,
                "focus_gap_to_leader_pct": None,
                "spread_note": "No successful values for this metric.",
            })
            continue

        sorted_values = sorted(values, key=lambda x: x[1], reverse=not lower_better)
        leader_company, leader_value, _ = sorted_values[0]
        laggard_company, laggard_value, _ = sorted_values[-1]
        nums = [v for _, v, _ in values]
        avg = sum(nums) / len(nums)
        med = median(nums)
        min_v = min(nums)
        max_v = max(nums)
        rng = max_v - min_v
        var = _variance(nums)
        std = sqrt(var) if var is not None else None
        cv = (std / avg) if std is not None and avg not in (0, None) else None

        if lower_better:
            top_vs_avg = _pct(avg - leader_value, avg)
        else:
            top_vs_avg = _pct(leader_value - avg, avg)

        focus_value = None
        for company, value, _dp in values:
            if company.lower() == focus_lower:
                focus_value = value
                break

        focus_vs_average = None
        focus_gap_to_leader = None
        if focus_value is not None and avg not in (None, 0):
            if lower_better:
                focus_vs_average = _pct(avg - focus_value, avg)
            else:
                focus_vs_average = _pct(focus_value - avg, avg)
        if focus_value is not None and leader_value not in (None, 0):
            if lower_better:
                focus_gap_to_leader = _pct(focus_value - leader_value, leader_value)
            else:
                focus_gap_to_leader = _pct(leader_value - focus_value, leader_value)

        if len(nums) == 1:
            spread_note = "Only one successful value; no meaningful peer spread."
        elif cv is None:
            spread_note = "Peer spread available, but coefficient of variation could not be computed."
        elif cv >= 0.75:
            spread_note = "Very wide peer spread; structural differences or unit/scope differences may be driving the range."
        elif cv >= 0.35:
            spread_note = "Moderate peer spread; compare source scope and denominators before drawing strong conclusions."
        else:
            spread_note = "Tight peer spread; values are relatively comparable across the group."

        rows.append({
            "metric": metric,
            "metric_label": label,
            "unit": unit,
            "direction": direction,
            "direction_reason": direction_reason,
            "n": len(nums),
            "leader_company": leader_company,
            "leader_value": leader_value,
            "laggard_company": laggard_company,
            "laggard_value": laggard_value,
            "average": avg,
            "median": med,
            "min": min_v,
            "max": max_v,
            "range": rng,
            "variance": var,
            "std_dev": std,
            "coefficient_of_variation": cv,
            "top_vs_average_pct": top_vs_avg,
            "focus_value": focus_value,
            "focus_vs_average_pct": focus_vs_average,
            "focus_gap_to_leader_pct": focus_gap_to_leader,
            "spread_note": spread_note,
        })

    return rows


def format_pct(value: Optional[float], *, precision: int = 1) -> str:
    if value is None:
        return "--"
    return f"{value:.{precision}f}%"


def context_marker_explanation() -> list[dict[str, str]]:
    """Plain-English explanation of the tool's context/evidence markers.

    These rows are meant for Streamlit and Excel.  They explain *how* the tool
    creates the context markers that appear in page/snippet/source columns, not
    just what the markers mean.
    """
    return [
        {
            "Marker": "Page marker",
            "Generated from": "PDF/CSR/ESG report parser",
            "How it is generated": (
                "When a PDF is converted to text, each extracted page is prefixed internally "
                "with a hidden token like __PAGE_12__. When a metric regex or AI prompt finds "
                "a value, the code checks the closest preceding token and stores page=12."
            ),
            "Where users see it": "Evidence sheet/page column, Company Website Evidence sheet, source snippets",
            "Accuracy note": "Strong when the source is a normal PDF page; weaker for scanned PDFs or image-only reports.",
        },
        {
            "Marker": "Sheet/tab marker",
            "Generated from": "Excel/CSV ESG data tables",
            "How it is generated": (
                "When an ESG workbook is flattened into searchable text, each worksheet is treated "
                "like a page and prefixed with a sheet marker. The matching sheet is then shown as "
                "source context."
            ),
            "Where users see it": "Evidence page/table fields and snippets",
            "Accuracy note": "Useful for ESG data books; analysts should still open the source workbook to confirm row/column context.",
        },
        {
            "Marker": "Snippet marker",
            "Generated from": "Text surrounding the matched value",
            "How it is generated": (
                "After a value is found, the tool stores roughly 240 characters around the match, "
                "strips internal page markers, and collapses whitespace."
            ),
            "Where users see it": "Evidence snippet, Official Website Data, Excel evidence ledger",
            "Accuracy note": "The snippet proves the value was near relevant words, but it is not a full citation by itself.",
        },
        {
            "Marker": "Metric context marker",
            "Generated from": "pipeline.metric_intelligence.metric_context()",
            "How it is generated": (
                "The metric name is matched against the registry and alias rules. The tool assigns "
                "unit, expected range, lower-vs-higher-is-better direction, and ranking rationale."
            ),
            "Where users see it": "Benchmark Unit Glossary, charts, Where Con Ed Stands, AI prompts",
            "Accuracy note": "Standard metrics are strongest; custom metrics use conservative keyword inference and should be reviewed.",
        },
        {
            "Marker": "Source-tier marker",
            "Generated from": "pipeline.source_policy and DataPoint.evidence_status()",
            "How it is generated": (
                "The source name/type and confidence score are classified into Verified, Review, AI Candidate, "
                "or Missing, with government/filing data ranked above company reports and AI candidates."
            ),
            "Where users see it": "Evidence status, Source Priority, Company Website Evidence, Excel export",
            "Accuracy note": "Source tier measures evidence strength, not whether the parser captured the right unit/scope/year.",
        },
        {
            "Marker": "Flag reason marker",
            "Generated from": "deterministic audit plus selected AI quality scan",
            "How it is generated": (
                "Hard-coded checks run over every value for plausible range, unit, year-like values, carbon scope, "
                "and peer outliers. If AI is enabled, provider comments are appended even when the final flag stays green."
            ),
            "Where users see it": "flag_reason column, Failures tab, Evidence sheet, Company Website Evidence sheet",
            "Accuracy note": "Flags never overwrite the underlying value; they tell the analyst what to trust, caveat, or investigate.",
        },
        {
            "Marker": "Official company website marker",
            "Generated from": "source URL/domain and source type",
            "How it is generated": (
                "The URL host is compared against a conservative official-domain map for each company. "
                "CSR/ESG reports and company pages are separated from regulatory sources."
            ),
            "Where users see it": "Official Website Data tab and Company Website Evidence Excel sheet",
            "Accuracy note": "Company-reported data is useful for community metrics but should be labeled separately from regulator-verified data.",
        },
    ]
