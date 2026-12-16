"""Typed data models for schema profiling, metric auditing, and MCP/A2A readiness scoring."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    """Severity level for schema, semantic, or metric readiness issues."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ReadinessTier(str, Enum):
    """Agent connection readiness gate classification."""

    READY = "READY"
    CONDITIONAL = "CONDITIONAL"
    NOT_READY = "NOT_READY"


@dataclass(slots=True)
class NumericStats:
    """Summary statistics for numeric or currency columns."""

    minimum: float
    maximum: float
    mean: float
    median: float
    stddev: float

    def to_dict(self) -> dict[str, float]:
        return {
            "min": round(self.minimum, 4),
            "max": round(self.maximum, 4),
            "mean": round(self.mean, 4),
            "median": round(self.median, 4),
            "stddev": round(self.stddev, 4),
        }


@dataclass(slots=True)
class ReadinessIssue:
    """Actionable finding that impacts MCP/A2A agent reliability or safety."""

    code: str
    dimension: str
    severity: Severity
    message: str
    recommendation: str
    target: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "dimension": self.dimension,
            "severity": self.severity.value,
            "target": self.target,
            "message": self.message,
            "recommendation": self.recommendation,
        }


@dataclass(slots=True)
class ColumnProfile:
    """Statistical and semantic profile for a single dataset column."""

    name: str
    inferred_type: str
    type_confidence: float
    row_count: int
    null_count: int
    null_ratio: float
    distinct_count: int
    uniqueness_ratio: float
    sample_values: list[str] = field(default_factory=list)
    detected_formats: list[str] = field(default_factory=list)
    pii_signals: list[str] = field(default_factory=list)
    is_cryptic_name: bool = False
    is_documented: bool = False
    description: str = ""
    numeric_stats: NumericStats | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "inferred_type": self.inferred_type,
            "type_confidence": round(self.type_confidence, 4),
            "row_count": self.row_count,
            "null_count": self.null_count,
            "null_ratio": round(self.null_ratio, 4),
            "distinct_count": self.distinct_count,
            "uniqueness_ratio": round(self.uniqueness_ratio, 4),
            "sample_values": self.sample_values,
            "detected_formats": self.detected_formats,
            "pii_signals": self.pii_signals,
            "is_cryptic_name": self.is_cryptic_name,
            "is_documented": self.is_documented,
            "description": self.description,
            "numeric_stats": self.numeric_stats.to_dict() if self.numeric_stats else None,
            "warnings": self.warnings,
        }
        return data


@dataclass(slots=True)
class DatasetProfile:
    """Full structural and quality profile for an enterprise dataset."""

    dataset_name: str
    row_count: int
    column_count: int
    duplicate_row_count: int
    primary_key_candidates: list[str]
    columns: list[ColumnProfile]
    issues: list[ReadinessIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_name": self.dataset_name,
            "row_count": self.row_count,
            "column_count": self.column_count,
            "duplicate_row_count": self.duplicate_row_count,
            "primary_key_candidates": self.primary_key_candidates,
            "columns": [col.to_dict() for col in self.columns],
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass(slots=True)
class MetricDefinition:
    """Business KPI definition declared for agentic MCP/A2A consumption."""

    name: str
    formula: str
    source_columns: list[str] = field(default_factory=list)
    grain: str = ""
    unit: str = ""
    owner: str = ""
    aliases: list[str] = field(default_factory=list)
    filters: str = ""
    domain: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MetricConflict:
    """Conflict between two business metric definitions sharing a name or alias."""

    metric_key: str
    definitions: list[MetricDefinition]
    conflict_reasons: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric_key": self.metric_key,
            "definitions": [defn.to_dict() for defn in self.definitions],
            "conflict_reasons": self.conflict_reasons,
        }


@dataclass(slots=True)
class DimensionScore:
    """Weighted readiness score for a single evaluation dimension."""

    name: str
    weight: float
    score: float
    weighted_contribution: float
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "weight": round(self.weight, 2),
            "score": round(self.score, 2),
            "weighted_contribution": round(self.weighted_contribution, 2),
            "summary": self.summary,
        }


@dataclass(slots=True)
class AuditReport:
    """Complete MCP/A2A Data-Quality & Context Readiness Audit Report."""

    dataset_profile: DatasetProfile
    overall_score: float
    readiness_tier: ReadinessTier
    dimensions: list[DimensionScore]
    metric_definitions: list[MetricDefinition]
    metric_conflicts: list[MetricConflict]
    issues: list[ReadinessIssue]
    recommendations: list[str]
    mcp_context_contract: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall_score": round(self.overall_score, 2),
            "readiness_tier": self.readiness_tier.value,
            "dimensions": [dim.to_dict() for dim in self.dimensions],
            "dataset_profile": self.dataset_profile.to_dict(),
            "metric_definitions": [m.to_dict() for m in self.metric_definitions],
            "metric_conflicts": [c.to_dict() for c in self.metric_conflicts],
            "issues": [issue.to_dict() for issue in self.issues],
            "recommendations": self.recommendations,
            "mcp_context_contract": self.mcp_context_contract,
        }
