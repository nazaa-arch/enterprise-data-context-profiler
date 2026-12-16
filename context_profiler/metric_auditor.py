"""Business metric and semantic context manifest auditor for MCP/A2A agents."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from .models import (
    DatasetProfile,
    MetricConflict,
    MetricDefinition,
    ReadinessIssue,
    Severity,
)

NUMERIC_FORMULA_HINTS = re.compile(r"\b(?:sum|avg|mean|median|stddev|ratio|margin|revenue|arr|mrr)\b", re.IGNORECASE)
CURRENCY_OR_RATE_HINTS = re.compile(r"(?:revenue|arr|mrr|cost|price|profit|margin|rate|churn|ltv|cac|arpu)", re.IGNORECASE)


def load_manifest(path: str | Path) -> dict[str, Any]:
    """Load a context manifest JSON file containing column docs, metrics, and governance metadata."""
    manifest_path = Path(path)
    if not manifest_path.exists():
        raise FileNotFoundError(f"Context manifest not found: {manifest_path}")
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Context manifest JSON must be an object.")
    return data


def parse_metrics(raw_metrics: list[dict[str, Any]] | None) -> list[MetricDefinition]:
    """Convert raw metric dictionaries into typed MetricDefinition objects."""
    if not raw_metrics:
        return []
    definitions: list[MetricDefinition] = []
    for item in raw_metrics:
        definitions.append(
            MetricDefinition(
                name=str(item.get("name", "")).strip(),
                formula=str(item.get("formula", "")).strip(),
                source_columns=[str(c).strip() for c in item.get("source_columns", []) if str(c).strip()],
                grain=str(item.get("grain", "")).strip(),
                unit=str(item.get("unit", "")).strip(),
                owner=str(item.get("owner", "")).strip(),
                aliases=[str(a).strip() for a in item.get("aliases", []) if str(a).strip()],
                filters=str(item.get("filters", "")).strip(),
                domain=str(item.get("domain", "")).strip(),
            )
        )
    return definitions


def _normalize_expr(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def audit_metrics(
    dataset_profile: DatasetProfile,
    metrics: list[MetricDefinition],
) -> tuple[list[MetricConflict], list[ReadinessIssue]]:
    """Audit metric definitions against dataset columns and cross-check for definition conflicts."""
    issues: list[ReadinessIssue] = []
    conflicts: list[MetricConflict] = []

    if not metrics:
        issues.append(
            ReadinessIssue(
                code="NO_METRIC_DEFINITIONS",
                dimension="Business Metric Alignment",
                severity=Severity.MEDIUM,
                target=dataset_profile.dataset_name,
                message="No business metric definitions or semantic contracts were supplied.",
                recommendation="Provide a metrics list in context_manifest.json so MCP/A2A agents compute KPIs consistently.",
            )
        )
        return conflicts, issues

    col_by_name = {col.name: col for col in dataset_profile.columns}

    # Group definitions by normalized name & aliases to detect semantic collisions
    buckets: dict[str, list[MetricDefinition]] = defaultdict(list)

    for metric in metrics:
        if not metric.name:
            issues.append(
                ReadinessIssue(
                    code="UNNAMED_METRIC",
                    dimension="Business Metric Alignment",
                    severity=Severity.HIGH,
                    target="metrics",
                    message="Encountered a metric definition with an empty 'name' field.",
                    recommendation="Assign a canonical snake_case or business name to every metric.",
                )
            )
            continue

        keys = {_normalize_expr(metric.name)}
        for alias in metric.aliases:
            keys.add(_normalize_expr(alias))
        for key in keys:
            if metric not in buckets[key]:
                buckets[key].append(metric)

        # Check source column existence
        missing_cols = [col for col in metric.source_columns if col not in col_by_name]
        if missing_cols:
            issues.append(
                ReadinessIssue(
                    code="METRIC_SCHEMA_DRIFT",
                    dimension="Business Metric Alignment",
                    severity=Severity.CRITICAL,
                    target=metric.name,
                    message=f"Metric '{metric.name}' references missing column(s): {', '.join(missing_cols)}.",
                    recommendation=f"Update '{metric.name}' source_columns or fix upstream schema drift before agent deployment.",
                )
            )

        # Check numeric compatibility when formula performs numeric aggregation (excluding pure COUNT)
        if NUMERIC_FORMULA_HINTS.search(metric.formula) and not re.search(r"\bcount\s*\(", metric.formula, re.IGNORECASE):
            for col_name in metric.source_columns:
                col_prof = col_by_name.get(col_name)
                if col_prof and col_prof.inferred_type not in {"integer", "float", "currency"}:
                    issues.append(
                        ReadinessIssue(
                            code="METRIC_TYPE_MISMATCH",
                            dimension="Business Metric Alignment",
                            severity=Severity.HIGH,
                            target=metric.name,
                            message=(
                                f"Metric '{metric.name}' aggregates '{col_name}' "
                                f"(inferred type '{col_prof.inferred_type}'), which is non-numeric."
                            ),
                            recommendation=f"Cast or clean '{col_name}' to numeric/currency, or adjust '{metric.name}' formula.",
                        )
                    )

        # Check owner/steward
        if not metric.owner:
            issues.append(
                ReadinessIssue(
                    code="UNOWNED_METRIC",
                    dimension="Governance, PII & Agent Guardrails",
                    severity=Severity.MEDIUM,
                    target=metric.name,
                    message=f"Metric '{metric.name}' has no assigned data steward or owner.",
                    recommendation=f"Assign an owner (team or email) for '{metric.name}' to establish accountability.",
                )
            )

        # Check time grain / unit clarity
        if not metric.grain or (CURRENCY_OR_RATE_HINTS.search(metric.name) and not metric.unit):
            missing_parts = []
            if not metric.grain:
                missing_parts.append("grain")
            if CURRENCY_OR_RATE_HINTS.search(metric.name) and not metric.unit:
                missing_parts.append("unit")
            issues.append(
                ReadinessIssue(
                    code="AMBIGUOUS_METRIC_GRAIN",
                    dimension="Business Metric Alignment",
                    severity=Severity.MEDIUM,
                    target=metric.name,
                    message=f"Metric '{metric.name}' lacks explicit {', '.join(missing_parts)} metadata.",
                    recommendation=f"Specify explicit {', '.join(missing_parts)} (e.g., grain='monthly', unit='USD' or 'percent') for '{metric.name}'.",
                )
            )

    # Evaluate grouped keys for conflicting definitions
    seen_conflict_pairs: set[tuple[str, ...]] = set()
    for key, defs in sorted(buckets.items()):
        if len(defs) < 2:
            continue

        reasons: list[str] = []
        formulas = {_normalize_expr(d.formula) for d in defs if d.formula}
        grains = {_normalize_expr(d.grain) for d in defs if d.grain}
        units = {_normalize_expr(d.unit) for d in defs if d.unit}
        filters = {_normalize_expr(d.filters) for d in defs}

        if len(formulas) > 1:
            reasons.append(f"conflicting formulas ({'; '.join(sorted(d.formula for d in defs))})")
        if len(grains) > 1:
            reasons.append(f"conflicting time grains ({', '.join(sorted(grains))})")
        if len(units) > 1:
            reasons.append(f"conflicting units ({', '.join(sorted(units))})")
        if len(filters) > 1:
            reasons.append("conflicting filter scopes")

        if reasons:
            pair_sig = tuple(sorted(f"{d.name}:{d.domain}:{d.formula}" for d in defs))
            if pair_sig in seen_conflict_pairs:
                continue
            seen_conflict_pairs.add(pair_sig)

            conflicts.append(
                MetricConflict(
                    metric_key=key,
                    definitions=defs,
                    conflict_reasons=reasons,
                )
            )
            issues.append(
                ReadinessIssue(
                    code="CONFLICTING_METRIC_DEFINITION",
                    dimension="Business Metric Alignment",
                    severity=Severity.CRITICAL,
                    target=key,
                    message=f"Metric '{key}' has conflicting definitions across tools/domains: {', '.join(reasons)}.",
                    recommendation=f"Consolidate '{key}' into a single canonical semantic definition before exposing to MCP/A2A agents.",
                )
            )

    return conflicts, issues
