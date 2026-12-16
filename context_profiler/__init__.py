"""Enterprise Data-Quality & Context Readiness Profiler.

Audits dataset schemas, semantic metadata, governance guardrails, and business
metric definitions before exposing enterprise data to MCP or A2A agents.
"""

from .metric_auditor import audit_metrics, load_manifest
from .models import (
    AuditReport,
    ColumnProfile,
    DatasetProfile,
    DimensionScore,
    MetricConflict,
    MetricDefinition,
    ReadinessIssue,
    ReadinessTier,
)
from .readiness import evaluate_readiness, profile_and_audit
from .reporters import format_json, format_markdown, format_text
from .schema_profiler import load_rows, profile_dataset

__all__ = [
    "AuditReport",
    "ColumnProfile",
    "DatasetProfile",
    "DimensionScore",
    "MetricConflict",
    "MetricDefinition",
    "ReadinessIssue",
    "ReadinessTier",
    "audit_metrics",
    "evaluate_readiness",
    "format_json",
    "format_markdown",
    "format_text",
    "load_manifest",
    "load_rows",
    "profile_and_audit",
    "profile_dataset",
]

__version__ = "0.1.0"
