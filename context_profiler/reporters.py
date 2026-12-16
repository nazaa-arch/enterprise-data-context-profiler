"""Output formatters (JSON, Markdown, and terminal text) for readiness audit reports."""

from __future__ import annotations

import json

from .models import AuditReport


def format_json(report: AuditReport, indent: int = 2) -> str:
    """Serialize AuditReport as structured JSON."""
    return json.dumps(report.to_dict(), indent=indent)


def format_markdown(report: AuditReport) -> str:
    """Render AuditReport as a shareable Markdown audit document."""
    ds = report.dataset_profile
    lines: list[str] = [
        f"# MCP/A2A Data-Quality & Context Readiness Report: `{ds.dataset_name}`",
        "",
        f"- **Overall Readiness Score:** **{report.overall_score:.1f} / 100**",
        f"- **Readiness Tier:** `{report.readiness_tier.value}`",
        f"- **Dataset Shape:** {ds.row_count} rows x {ds.column_count} columns (duplicates: {ds.duplicate_row_count})",
        f"- **Primary Key Candidates:** {', '.join(ds.primary_key_candidates) if ds.primary_key_candidates else 'None detected'}",
        "",
        "## Dimension Breakdown",
        "",
        "| Dimension | Weight | Score | Summary |",
        "|---|---:|---:|---|",
    ]

    for dim in report.dimensions:
        lines.append(f"| {dim.name} | {dim.weight:.0%} | {dim.score:.1f} | {dim.summary} |")

    lines.extend([
        "",
        "## Column Profiles",
        "",
        "| Column | Type (Conf) | Nulls | Distinct | Documented | PII Signals |",
        "|---|---|---:|---:|---|---|",
    ])
    for col in ds.columns:
        pii = ", ".join(col.pii_signals) if col.pii_signals else "-"
        doc = "Yes" if col.is_documented else "No"
        lines.append(
            f"| `{col.name}` | {col.inferred_type} ({col.type_confidence:.0%}) | "
            f"{col.null_count} ({col.null_ratio:.0%}) | {col.distinct_count} | {doc} | {pii} |"
        )

    if report.metric_conflicts:
        lines.extend(["", "## Metric Definition Conflicts", ""])
        for conflict in report.metric_conflicts:
            lines.append(f"- **`{conflict.metric_key}`**: {'; '.join(conflict.conflict_reasons)}")

    lines.extend(["", f"## Readiness Issues ({len(report.issues)})", ""])
    if not report.issues:
        lines.append("No readiness issues detected.")
    else:
        for issue in report.issues:
            lines.append(
                f"- **[{issue.severity.value.upper()}] `{issue.code}`** (`{issue.target}`): {issue.message}"
            )

    if report.recommendations:
        lines.extend(["", "## Recommended Remediations", ""])
        for idx, rec in enumerate(report.recommendations, start=1):
            lines.append(f"{idx}. {rec}")

    return "\n".join(lines) + "\n"


def format_text(report: AuditReport) -> str:
    """Render a concise terminal-friendly summary of the readiness audit."""
    ds = report.dataset_profile
    lines: list[str] = [
        "=" * 72,
        f"MCP/A2A Context Readiness Audit :: {ds.dataset_name}",
        "=" * 72,
        f"Score : {report.overall_score:.1f} / 100   |   Tier: {report.readiness_tier.value}",
        f"Shape : {ds.row_count} rows x {ds.column_count} cols   |   Duplicates: {ds.duplicate_row_count}",
        f"PK(s) : {', '.join(ds.primary_key_candidates) if ds.primary_key_candidates else 'None'}",
        "",
        "Dimensions:",
    ]
    for dim in report.dimensions:
        bar_len = int(round(dim.score / 5))
        bar = "#" * bar_len + "-" * (20 - bar_len)
        lines.append(f"  - {dim.name:<36} [{bar}] {dim.score:5.1f} (w={dim.weight:.0%})")

    if report.metric_conflicts:
        lines.append("")
        lines.append(f"Metric Conflicts ({len(report.metric_conflicts)}):")
        for conflict in report.metric_conflicts:
            lines.append(f"  ! {conflict.metric_key}: {', '.join(conflict.conflict_reasons)}")

    lines.append("")
    lines.append(f"Issues ({len(report.issues)}):")
    if not report.issues:
        lines.append("  (none)")
    else:
        for issue in report.issues:
            lines.append(f"  [{issue.severity.value.upper():<8}] {issue.code} ({issue.target}): {issue.message}")

    if report.recommendations:
        lines.append("")
        lines.append("Top Remediations:")
        for idx, rec in enumerate(report.recommendations[:5], start=1):
            lines.append(f"  {idx}. {rec}")

    lines.append("=" * 72)
    return "\n".join(lines)
