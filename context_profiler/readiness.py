"""Weighted readiness scoring engine and MCP/A2A context contract generator."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .metric_auditor import audit_metrics, load_manifest, parse_metrics
from .models import (
    AuditReport,
    DatasetProfile,
    DimensionScore,
    MetricConflict,
    MetricDefinition,
    ReadinessIssue,
    ReadinessTier,
    Severity,
)
from .schema_profiler import load_rows, profile_dataset

DIMENSION_WEIGHTS: dict[str, float] = {
    "Schema Hygiene & Type Consistency": 0.25,
    "Completeness & Null Integrity": 0.20,
    "Semantic Clarity & Documentation": 0.20,
    "Business Metric Alignment": 0.20,
    "Governance, PII & Agent Guardrails": 0.15,
}

SEVERITY_PENALTIES: dict[Severity, float] = {
    Severity.CRITICAL: 28.0,
    Severity.HIGH: 16.0,
    Severity.MEDIUM: 9.0,
    Severity.LOW: 4.0,
}

SEVERITY_ORDER: dict[Severity, int] = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
}


def _clamp_score(value: float) -> float:
    return max(0.0, min(100.0, value))


def _score_dimensions(
    dataset_profile: DatasetProfile,
    issues: list[ReadinessIssue],
    metrics: list[MetricDefinition],
) -> list[DimensionScore]:
    penalties: dict[str, float] = {dim: 0.0 for dim in DIMENSION_WEIGHTS}
    for issue in issues:
        if issue.dimension in penalties:
            penalties[issue.dimension] += SEVERITY_PENALTIES[issue.severity]

    # Factor in overall dataset completeness and documentation coverage
    if dataset_profile.columns:
        avg_null_ratio = sum(c.null_ratio for c in dataset_profile.columns) / len(dataset_profile.columns)
        doc_ratio = sum(1 for c in dataset_profile.columns if c.is_documented) / len(dataset_profile.columns)
        avg_type_conf = sum(c.type_confidence for c in dataset_profile.columns) / len(dataset_profile.columns)
    else:
        avg_null_ratio = 1.0
        doc_ratio = 0.0
        avg_type_conf = 0.0

    # Base scores reflect empirical dataset ratios minus discrete issue penalties
    base_scores = {
        "Schema Hygiene & Type Consistency": 100.0 * avg_type_conf,
        "Completeness & Null Integrity": 100.0 * (1.0 - avg_null_ratio),
        "Semantic Clarity & Documentation": 60.0 + 40.0 * doc_ratio,
        "Business Metric Alignment": 100.0 if metrics else 70.0,
        "Governance, PII & Agent Guardrails": 100.0,
    }

    dimensions: list[DimensionScore] = []
    for dim_name, weight in DIMENSION_WEIGHTS.items():
        raw_score = _clamp_score(base_scores[dim_name] - penalties[dim_name])
        contribution = raw_score * weight
        dim_issues = [i for i in issues if i.dimension == dim_name]
        if not dim_issues:
            summary = "Healthy — no blocking issues detected."
        else:
            summary = f"{len(dim_issues)} issue(s) detected; top severity: {min(dim_issues, key=lambda x: SEVERITY_ORDER[x.severity]).severity.value}."
        dimensions.append(
            DimensionScore(
                name=dim_name,
                weight=weight,
                score=raw_score,
                weighted_contribution=contribution,
                summary=summary,
            )
        )
    return dimensions


def _build_mcp_context_contract(
    dataset_profile: DatasetProfile,
    metrics: list[MetricDefinition],
    overall_score: float,
    tier: ReadinessTier,
) -> dict[str, Any]:
    """Build a machine-readable MCP/A2A context contract with safety guardrails."""
    exposed_columns: list[dict[str, Any]] = []
    blocked_pii_columns: list[str] = []

    for col in dataset_profile.columns:
        if col.pii_signals:
            blocked_pii_columns.append(col.name)
        exposed_columns.append(
            {
                "name": col.name,
                "type": col.inferred_type,
                "description": col.description or (f"Auto-inferred {col.inferred_type} column" if not col.is_cryptic_name else "NEEDS_DESCRIPTION"),
                "nullable": col.null_count > 0,
                "pii_restricted": bool(col.pii_signals),
                "allowed_for_agent": not bool(col.pii_signals) and not col.is_cryptic_name,
            }
        )

    return {
        "contract_version": "mcp-context-v1",
        "dataset": dataset_profile.dataset_name,
        "readiness_tier": tier.value,
        "readiness_score": round(overall_score, 2),
        "primary_keys": dataset_profile.primary_key_candidates,
        "agent_access_mode": (
            "autonomous_read"
            if tier == ReadinessTier.READY
            else "human_in_the_loop_sandbox"
            if tier == ReadinessTier.CONDITIONAL
            else "blocked"
        ),
        "redacted_or_restricted_columns": blocked_pii_columns,
        "columns": exposed_columns,
        "canonical_metrics": [
            {
                "name": m.name,
                "formula": m.formula,
                "grain": m.grain or "UNSPECIFIED",
                "unit": m.unit or "UNSPECIFIED",
                "owner": m.owner or "UNASSIGNED",
            }
            for m in metrics
        ],
    }


def evaluate_readiness(
    dataset_profile: DatasetProfile,
    metrics: list[MetricDefinition] | None = None,
    manifest: dict[str, Any] | None = None,
) -> AuditReport:
    """Combine dataset profiling and metric auditing into an AuditReport."""
    metric_list = metrics if metrics is not None else parse_metrics((manifest or {}).get("metrics"))
    conflicts, metric_issues = audit_metrics(dataset_profile, metric_list)

    all_issues = list(dataset_profile.issues) + metric_issues

    # Optional dataset-level governance checks from manifest
    if manifest is not None and not manifest.get("owner"):
        all_issues.append(
            ReadinessIssue(
                code="UNOWNED_DATASET",
                dimension="Governance, PII & Agent Guardrails",
                severity=Severity.LOW,
                target=dataset_profile.dataset_name,
                message="Dataset manifest does not specify an accountable data owner.",
                recommendation="Set top-level 'owner' in context_manifest.json for incident escalation.",
            )
        )

    all_issues.sort(key=lambda issue: (SEVERITY_ORDER[issue.severity], issue.dimension, issue.target))

    dimensions = _score_dimensions(dataset_profile, all_issues, metric_list)
    overall_score = _clamp_score(sum(d.weighted_contribution for d in dimensions))

    has_critical = any(i.severity == Severity.CRITICAL for i in all_issues)
    if overall_score >= 85.0 and not has_critical:
        tier = ReadinessTier.READY
    elif overall_score >= 65.0 and not any(i.code == "EMPTY_DATASET" for i in all_issues):
        tier = ReadinessTier.CONDITIONAL
    else:
        tier = ReadinessTier.NOT_READY

    # Deduplicated ordered recommendations
    recommendations: list[str] = []
    seen_recs: set[str] = set()
    for issue in all_issues:
        if issue.recommendation not in seen_recs:
            seen_recs.add(issue.recommendation)
            recommendations.append(issue.recommendation)

    contract = _build_mcp_context_contract(dataset_profile, metric_list, overall_score, tier)

    return AuditReport(
        dataset_profile=dataset_profile,
        overall_score=overall_score,
        readiness_tier=tier,
        dimensions=dimensions,
        metric_definitions=metric_list,
        metric_conflicts=conflicts,
        issues=all_issues,
        recommendations=recommendations,
        mcp_context_contract=contract,
    )


def profile_and_audit(
    dataset_path: str | Path,
    manifest_path: str | Path | None = None,
) -> AuditReport:
    """End-to-end helper: load dataset + optional manifest, profile schema, audit metrics, and score."""
    rows, headers = load_rows(dataset_path)
    manifest = load_manifest(manifest_path) if manifest_path else {}

    dataset_name = str(manifest.get("dataset_name") or Path(dataset_path).stem)
    column_metadata = manifest.get("columns") if isinstance(manifest.get("columns"), dict) else None
    pii_allowlist = set(manifest.get("pii_allowlist", [])) if isinstance(manifest.get("pii_allowlist"), list) else set()

    dataset_profile = profile_dataset(
        rows=rows,
        dataset_name=dataset_name,
        headers=headers,
        column_metadata=column_metadata,
        pii_allowlist=pii_allowlist,
    )
    return evaluate_readiness(dataset_profile=dataset_profile, manifest=manifest or None)
