"""Export the cost optimisation report as JSON and/or a self-contained HTML page."""

from __future__ import annotations

from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

from .storage import write_json, write_text

SUPPORTED_FORMATS = ("json", "html")


def _slug(text: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "_" for ch in text)
    return "_".join(part for part in cleaned.split("_") if part) or "report"


def _inr(value: Any) -> str:
    return f"&#8377;{float(value):,.0f}"


def export_report(
    report: dict[str, Any],
    destination: Path,
    formats: tuple[str, ...] = SUPPORTED_FORMATS,
    *,
    profile: dict[str, Any] | None = None,
    billing: list[dict[str, Any]] | None = None,
) -> list[Path]:
    """Write the report in each requested format and return the created paths."""
    unknown = set(formats) - set(SUPPORTED_FORMATS)
    if unknown:
        raise ValueError(f"Unsupported export format(s): {', '.join(sorted(unknown))}")

    stem = f"{_slug(report['project_name'])}_{datetime.now():%Y%m%d_%H%M%S}"
    written: list[Path] = []
    if "json" in formats:
        path = destination / f"{stem}.json"
        write_json(path, report)
        written.append(path)
    if "html" in formats:
        path = destination / f"{stem}.html"
        write_text(path, render_html(report, profile=profile, billing=billing))
        written.append(path)
    return written


# --------------------------------------------------------------------------- #
# HTML rendering
# --------------------------------------------------------------------------- #

_CSS = """
:root { --ink:#1d2433; --muted:#5b6475; --line:#e3e6ec; --bg:#f6f7f9; --card:#fff;
        --accent:#2b5cd6; --good:#1a7f4b; --bad:#b42318; --warn:#b54708; }
* { box-sizing:border-box; }
body { margin:0; font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
       color:var(--ink); background:var(--bg); }
main { max-width:1080px; margin:0 auto; padding:40px 24px 64px; }
h1 { font-size:28px; margin:0 0 4px; } h2 { font-size:19px; margin:40px 0 14px; }
.meta { color:var(--muted); font-size:13px; }
.kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; margin-top:24px; }
.kpi { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px 16px; }
.kpi .label { color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
.kpi .value { font-size:22px; font-weight:650; margin-top:4px; font-variant-numeric:tabular-nums; }
.bad { color:var(--bad); } .good { color:var(--good); }
.panel { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:18px 20px; }
.bar-row { display:grid; grid-template-columns:200px 1fr 110px; gap:12px; align-items:center; padding:5px 0; }
.bar { height:10px; background:#e8ecf5; border-radius:5px; overflow:hidden; }
.bar span { display:block; height:100%; background:var(--accent); }
.num { text-align:right; font-variant-numeric:tabular-nums; }
table { width:100%; border-collapse:collapse; font-size:13.5px; }
th, td { text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); vertical-align:top; }
th { color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; letter-spacing:.03em; }
.rec { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:18px 20px; margin-bottom:12px; }
.rec-head { display:flex; justify-content:space-between; gap:16px; align-items:baseline; }
.rec h3 { margin:0; font-size:16px; }
.saving { color:var(--good); font-weight:650; white-space:nowrap; }
.tags { margin:8px 0; display:flex; flex-wrap:wrap; gap:6px; }
.tag { font-size:12px; padding:2px 8px; border-radius:999px; background:#eef1f6; color:var(--muted); }
.tag.low { background:#e6f4ec; color:var(--good); } .tag.medium { background:#fdf1e3; color:var(--warn); }
.tag.high { background:#fde8e7; color:var(--bad); }
ol { margin:8px 0 0; padding-left:20px; }
dl { display:grid; grid-template-columns:200px 1fr; gap:6px 16px; margin:0; }
dt { color:var(--muted); }
footer { margin-top:48px; color:var(--muted); font-size:12px; }
"""


def _kpi(label: str, value: str, css_class: str = "") -> str:
    return (f'<div class="kpi"><div class="label">{escape(label)}</div>'
            f'<div class="value {css_class}">{value}</div></div>')


def _bars(costs: dict[str, Any], total: float) -> str:
    rows = []
    for name, cost in costs.items():
        share = (float(cost) / total * 100) if total else 0
        rows.append(
            f'<div class="bar-row"><div>{escape(str(name))}</div>'
            f'<div class="bar"><span style="width:{share:.1f}%"></span></div>'
            f'<div class="num">{_inr(cost)} <span class="meta">({share:.0f}%)</span></div></div>'
        )
    return f'<div class="panel">{"".join(rows)}</div>'


def _profile_section(profile: dict[str, Any]) -> str:
    stack = ", ".join(f"{escape(k)}: {escape(str(v))}" for k, v in profile.get("tech_stack", {}).items())
    nfrs = ", ".join(escape(n) for n in profile.get("non_functional_requirements", [])) or "None stated"
    return (
        "<h2>Project profile</h2><div class=\"panel\"><dl>"
        f"<dt>Description</dt><dd>{escape(profile.get('description', ''))}</dd>"
        f"<dt>Tech stack</dt><dd>{stack}</dd>"
        f"<dt>Non-functional requirements</dt><dd>{nfrs}</dd>"
        "</dl></div>"
    )


def _billing_section(billing: list[dict[str, Any]]) -> str:
    rows = "".join(
        f"<tr><td>{escape(r['service'])}</td><td>{escape(r['resource_id'])}</td>"
        f"<td>{escape(r.get('category', ''))}</td><td>{escape(r['usage_type'])}</td>"
        f"<td class=\"num\">{r['usage_quantity']:,} {escape(r['unit'])}</td>"
        f"<td class=\"num\">{_inr(r['cost_inr'])}</td></tr>"
        for r in sorted(billing, key=lambda r: r["cost_inr"], reverse=True)
    )
    return (
        "<h2>Billing line items</h2><div class=\"panel\"><table>"
        "<tr><th>Service</th><th>Resource</th><th>Category</th><th>Usage type</th>"
        "<th class=\"num\">Usage</th><th class=\"num\">Cost</th></tr>"
        f"{rows}</table></div>"
    )


def _recommendation_card(index: int, rec: dict[str, Any]) -> str:
    steps = "".join(f"<li>{escape(step)}</li>" for step in rec["steps"])
    providers = "".join(f'<span class="tag">{escape(p)}</span>' for p in rec["cloud_providers"])
    effort, risk = rec["implementation_effort"], rec["risk_level"]
    return (
        f'<div class="rec"><div class="rec-head"><h3>{index}. {escape(rec["title"])}</h3>'
        f'<div class="saving">save {_inr(rec["potential_savings"])}/mo</div></div>'
        f'<div class="tags"><span class="tag">{escape(rec["service"])}</span>'
        f'<span class="tag">{escape(rec["recommendation_type"].replace("_", " "))}</span>'
        f'<span class="tag {escape(effort)}">effort: {escape(effort)}</span>'
        f'<span class="tag {escape(risk)}">risk: {escape(risk)}</span>{providers}</div>'
        f'<div>{escape(rec["description"])} '
        f'<span class="meta">Current cost: {_inr(rec["current_cost"])}/mo.</span></div>'
        f"<ol>{steps}</ol></div>"
    )


def render_html(
    report: dict[str, Any],
    *,
    profile: dict[str, Any] | None = None,
    billing: list[dict[str, Any]] | None = None,
) -> str:
    """Render the report as a standalone HTML document (no external assets)."""
    analysis, summary = report["analysis"], report["summary"]
    total = float(analysis["total_monthly_cost"])
    variance = float(analysis["budget_variance"])
    over = analysis["is_over_budget"]
    variance_label = "Over budget by" if over else "Under budget by"
    projected_ok = summary.get("projected_within_budget")

    kpis = "".join([
        _kpi("Monthly cost", _inr(total)),
        _kpi("Budget", _inr(analysis["budget"]) if analysis["budget"] else "Not set"),
        _kpi(variance_label, _inr(abs(variance)), "bad" if over else "good"),
        _kpi("Achievable savings", _inr(summary["estimated_achievable_savings"]), "good"),
        _kpi("Projected cost", _inr(summary["projected_monthly_cost"]),
             "good" if projected_ok else ("bad" if projected_ok is False else "")),
    ])
    recommendations = "".join(
        _recommendation_card(i, rec) for i, rec in enumerate(report["recommendations"], start=1)
    )
    months = ", ".join(analysis.get("billing_months", []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cost Optimization Report - {escape(report['project_name'])}</title>
<style>{_CSS}</style>
</head>
<body>
<main>
  <h1>{escape(report['project_name'])}</h1>
  <div class="meta">Cloud cost optimization report &middot; billing month {escape(months)}
    &middot; generated {escape(report.get('generated_at', ''))} &middot; model {escape(report.get('llm_model', ''))}</div>
  <div class="kpis">{kpis}</div>
  {_profile_section(profile) if profile else ""}
  <h2>Cost by service</h2>
  {_bars(analysis['service_costs'], total)}
  <h2>Cost by category</h2>
  {_bars(analysis.get('category_costs', {}), total)}
  <h2>Recommendations ({summary['recommendations_count']})</h2>
  <p class="meta">Total of all recommendations: {_inr(summary['total_potential_savings'])}/mo
    ({summary['savings_percentage']}% of current cost). Several recommendations can target the
    same service, so the achievable estimate counts only the best one per service.</p>
  {recommendations}
  {_billing_section(billing) if billing else ""}
  <footer>Generated by Cloud Cost Optimizer. Billing data is synthetic and LLM-generated.</footer>
</main>
</body>
</html>
"""
