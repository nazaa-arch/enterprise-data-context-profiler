"""Dataset loader and schema/quality profiler for MCP & A2A readiness auditing."""

from __future__ import annotations

import csv
import json
import math
import re
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from .models import ColumnProfile, DatasetProfile, NumericStats, ReadinessIssue, Severity

NULL_TOKENS = frozenset({"", "null", "none", "na", "n/a", "nan", "nil", "tbd", "unknown", "-"})
BOOL_TOKENS = frozenset({"true", "false", "yes", "no", "y", "n", "0", "1"})

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
INT_RE = re.compile(r"^[+-]?\d+$")
FLOAT_RE = re.compile(r"^[+-]?(?:\d+\.\d+|\d+\.|\.\d+|\d+)(?:[eE][+-]?\d+)?$")
CURRENCY_RE = re.compile(r"^(?:[$€£¥]|USD|EUR|IDR|Rp)\s*[+-]?\d[\d,]*(?:\.\d+)?$|^[+-]?\d[\d,]*(?:\.\d+)?\s*(?:USD|EUR|IDR)$", re.IGNORECASE)
PHONE_RE = re.compile(r"^(?:\+?\d[\d\s\-()]{7,}\d)$")
SSN_RE = re.compile(r"^\d{3}-\d{2}-\d{4}$")

DATE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ISO-8601 Date (YYYY-MM-DD)", re.compile(r"^\d{4}-\d{2}-\d{2}$")),
    ("US Slash Date (MM/DD/YYYY)", re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")),
    ("EU Dash Date (DD-MM-YYYY)", re.compile(r"^\d{2}-\d{2}-\d{4}$")),
    ("ISO-8601 Datetime", re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$")),
]

CRYPTIC_NAME_RE = re.compile(
    r"^(?:col|fld|field|attr|var|val|f|c|v|x|y|z|tmp|misc|col_?\d+|attr_?[a-z0-9]+|[a-z]{1,2}_?\d{1,3})$",
    re.IGNORECASE,
)

PII_NAME_KEYWORDS: dict[str, str] = {
    "email": "email_address",
    "mail": "email_address",
    "phone": "phone_number",
    "mobile": "phone_number",
    "tel": "phone_number",
    "ssn": "national_id",
    "nik": "national_id",
    "passport": "national_id",
    "salary": "compensation",
    "wage": "compensation",
    "dob": "birth_date",
    "birth": "birth_date",
    "address": "street_address",
    "password": "secret_credential",
    "secret": "secret_credential",
    "token": "secret_credential",
    "api_key": "secret_credential",
}


def is_null_value(value: Any) -> bool:
    """Return True if a cell represents missing or placeholder null semantics."""
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    text = str(value).strip().lower()
    return text in NULL_TOKENS


def _clean_currency(text: str) -> float | None:
    stripped = re.sub(r"[^0-9.\-+]", "", text.replace(",", ""))
    if not stripped or stripped in {"+", "-", "."}:
        return None
    try:
        return float(stripped)
    except ValueError:
        return None


def _classify_scalar(text: str) -> tuple[str, str | None]:
    """Classify a single non-null string value and optionally report a date/currency format."""
    if UUID_RE.match(text):
        return "uuid", None
    if EMAIL_RE.match(text):
        return "email", None
    for fmt_label, pattern in DATE_PATTERNS:
        if pattern.match(text):
            kind = "datetime" if "Datetime" in fmt_label else "date"
            return kind, fmt_label
    if text.lower() in BOOL_TOKENS:
        # Defer '0'/'1' slightly if column has larger integers; handled at column level too
        return "boolean", None
    if INT_RE.match(text):
        return "integer", None
    if FLOAT_RE.match(text):
        return "float", None
    if CURRENCY_RE.match(text):
        currency_prefix = re.match(r"^(?:[$€£¥]|USD|EUR|IDR|Rp)", text, re.IGNORECASE)
        fmt = f"Currency ({currency_prefix.group(0).upper()})" if currency_prefix else "Currency"
        return "currency", fmt
    if PHONE_RE.match(text):
        return "phone", None
    return "string", None


def _is_cryptic_column_name(name: str) -> bool:
    cleaned = name.strip()
    if not cleaned:
        return True
    if CRYPTIC_NAME_RE.match(cleaned):
        return True
    # Short single-segment cryptic codes like c_seg_01 or x12
    if re.match(r"^[a-z]_[a-z0-9]{1,4}_\d+$", cleaned, re.IGNORECASE):
        return True
    return len(cleaned) <= 2


def _detect_pii_signals(col_name: str, non_null_values: list[str], inferred_type: str) -> list[str]:
    signals: set[str] = set()
    lower_name = col_name.lower()
    for keyword, signal in PII_NAME_KEYWORDS.items():
        if keyword in lower_name:
            signals.add(signal)

    if inferred_type == "email":
        signals.add("email_address")
    if inferred_type == "phone":
        signals.add("phone_number")

    sample = non_null_values[:200]
    if sample:
        if any(EMAIL_RE.match(v) for v in sample):
            signals.add("email_address")
        if any(SSN_RE.match(v) for v in sample):
            signals.add("national_id")

    return sorted(signals)


def load_rows(path: str | Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Load rows and column headers from CSV, JSON array, or JSONL files."""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Dataset file not found: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            headers = list(reader.fieldnames or [])
            rows = [dict(row) for row in reader]
            return rows, headers

    if suffix in {".json", ".jsonl", ".ndjson"}:
        raw_text = file_path.read_text(encoding="utf-8").strip()
        if not raw_text:
            return [], []
        if suffix == ".json":
            payload = json.loads(raw_text)
            if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
                records = payload["rows"]
            elif isinstance(payload, list):
                records = payload
            else:
                raise ValueError("JSON dataset must be a list of objects or an object with a 'rows' list.")
        else:
            records = [json.loads(line) for line in raw_text.splitlines() if line.strip()]

        headers_seen: list[str] = []
        seen_set: set[str] = set()
        for rec in records:
            if not isinstance(rec, dict):
                raise ValueError("Each record in a JSON/JSONL dataset must be a JSON object.")
            for key in rec.keys():
                if key not in seen_set:
                    seen_set.add(key)
                    headers_seen.append(key)
        return records, headers_seen

    raise ValueError(f"Unsupported dataset extension '{suffix}'. Expected .csv, .json, or .jsonl.")


def _infer_column_type(non_null_values: list[str]) -> tuple[str, float, list[str]]:
    if not non_null_values:
        return "empty", 0.0, []

    type_counts: Counter[str] = Counter()
    formats: set[str] = set()
    for val in non_null_values:
        kind, fmt = _classify_scalar(val)
        type_counts[kind] += 1
        if fmt:
            formats.add(fmt)

    # Collapse integer + float into float when mixed cleanly
    if "integer" in type_counts and "float" in type_counts:
        type_counts["float"] += type_counts.pop("integer")

    # Collapse boolean '0'/'1' into integer if other integers exist
    if "boolean" in type_counts and "integer" in type_counts:
        bool_vals = [v for v in non_null_values if v in {"0", "1"}]
        if len(bool_vals) == type_counts["boolean"]:
            type_counts["integer"] += type_counts.pop("boolean")

    dominant_type, dominant_count = type_counts.most_common(1)[0]
    confidence = dominant_count / len(non_null_values)
    return dominant_type, confidence, sorted(formats)


def _compute_numeric_stats(non_null_values: list[str], inferred_type: str) -> NumericStats | None:
    if inferred_type not in {"integer", "float", "currency"}:
        return None
    numbers: list[float] = []
    for val in non_null_values:
        num = _clean_currency(val) if inferred_type == "currency" else None
        if num is None and inferred_type != "currency":
            try:
                num = float(val)
            except ValueError:
                num = None
        if num is not None and not math.isnan(num):
            numbers.append(num)
    if not numbers:
        return None
    return NumericStats(
        minimum=min(numbers),
        maximum=max(numbers),
        mean=statistics.fmean(numbers),
        median=statistics.median(numbers),
        stddev=statistics.pstdev(numbers) if len(numbers) > 1 else 0.0,
    )


def profile_dataset(
    rows: Iterable[dict[str, Any]],
    dataset_name: str = "dataset",
    headers: list[str] | None = None,
    column_metadata: dict[str, dict[str, Any]] | None = None,
    pii_allowlist: set[str] | None = None,
) -> DatasetProfile:
    """Profile a dataset's schema, completeness, format consistency, and agent safety."""
    row_list = list(rows)
    if headers is None:
        headers_acc: list[str] = []
        seen: set[str] = set()
        for row in row_list:
            for key in row.keys():
                if key not in seen:
                    seen.add(key)
                    headers_acc.append(key)
        headers = headers_acc

    col_meta = column_metadata or {}
    allowlist = pii_allowlist or set()

    # Duplicate row check
    row_signatures = Counter(
        tuple((h, "" if is_null_value(r.get(h)) else str(r.get(h)).strip()) for h in headers)
        for r in row_list
    )
    duplicate_row_count = sum(count - 1 for count in row_signatures.values() if count > 1)

    columns: list[ColumnProfile] = []
    issues: list[ReadinessIssue] = []
    pk_candidates: list[str] = []

    if not row_list:
        issues.append(
            ReadinessIssue(
                code="EMPTY_DATASET",
                dimension="Completeness & Null Integrity",
                severity=Severity.CRITICAL,
                target=dataset_name,
                message="Dataset contains 0 rows; MCP/A2A agents cannot ground answers on empty data.",
                recommendation="Load non-empty records or verify upstream ETL ingestion before exposing this dataset.",
            )
        )

    for col_name in headers:
        raw_values = [row.get(col_name) for row in row_list]
        non_null = [str(v).strip() for v in raw_values if not is_null_value(v)]
        null_count = len(raw_values) - len(non_null)
        row_count = len(raw_values)
        null_ratio = (null_count / row_count) if row_count else 1.0

        distinct_vals = set(non_null)
        distinct_count = len(distinct_vals)
        uniqueness_ratio = (distinct_count / len(non_null)) if non_null else 0.0

        inferred_type, type_confidence, detected_formats = _infer_column_type(non_null)
        numeric_stats = _compute_numeric_stats(non_null, inferred_type)
        pii_signals = _detect_pii_signals(col_name, non_null, inferred_type)
        cryptic = _is_cryptic_column_name(col_name)

        meta_entry = col_meta.get(col_name, {})
        description = str(meta_entry.get("description", "")).strip()
        is_documented = bool(description)
        is_redacted = bool(meta_entry.get("redacted", False)) or col_name in allowlist

        warnings: list[str] = []

        # Primary key candidate detection
        if row_count > 0 and null_count == 0 and distinct_count == row_count:
            if "id" in col_name.lower() or inferred_type in {"uuid", "integer", "string"}:
                pk_candidates.append(col_name)

        # Issue checks
        if row_count > 0 and null_ratio > 0.30:
            sev = Severity.HIGH if null_ratio > 0.60 else Severity.MEDIUM
            msg = f"Column '{col_name}' has {null_ratio:.0%} missing/placeholder values ({null_count}/{row_count})."
            warnings.append(msg)
            issues.append(
                ReadinessIssue(
                    code="HIGH_NULL_RATIO",
                    dimension="Completeness & Null Integrity",
                    severity=sev,
                    target=col_name,
                    message=msg,
                    recommendation=f"Backfill '{col_name}' or document explicit null-handling rules in the MCP schema contract.",
                )
            )

        if non_null and type_confidence < 0.90:
            msg = f"Column '{col_name}' has mixed types (dominant '{inferred_type}' at {type_confidence:.0%} confidence)."
            warnings.append(msg)
            issues.append(
                ReadinessIssue(
                    code="MIXED_COLUMN_TYPES",
                    dimension="Schema Hygiene & Type Consistency",
                    severity=Severity.HIGH,
                    target=col_name,
                    message=msg,
                    recommendation=f"Normalize '{col_name}' to a single strict data type before exposing SQL/tool schemas to agents.",
                )
            )

        if len(detected_formats) > 1:
            msg = f"Column '{col_name}' mixes multiple formats: {', '.join(detected_formats)}."
            warnings.append(msg)
            issues.append(
                ReadinessIssue(
                    code="FORMAT_DRIFT",
                    dimension="Schema Hygiene & Type Consistency",
                    severity=Severity.HIGH,
                    target=col_name,
                    message=msg,
                    recommendation=f"Standardize '{col_name}' (e.g., ISO-8601 dates or single currency code) to prevent agent filter/aggregation errors.",
                )
            )

        if cryptic and not is_documented:
            msg = f"Column '{col_name}' has a cryptic identifier and no semantic description."
            warnings.append(msg)
            issues.append(
                ReadinessIssue(
                    code="CRYPTIC_COLUMN_NAME",
                    dimension="Semantic Clarity & Documentation",
                    severity=Severity.HIGH,
                    target=col_name,
                    message=msg,
                    recommendation=f"Rename '{col_name}' to a business-readable name or map an explicit semantic description in context_manifest.json.",
                )
            )
        elif not is_documented and col_meta:
            msg = f"Column '{col_name}' is missing from semantic documentation in the manifest."
            warnings.append(msg)
            issues.append(
                ReadinessIssue(
                    code="UNDOCUMENTED_COLUMN",
                    dimension="Semantic Clarity & Documentation",
                    severity=Severity.LOW,
                    target=col_name,
                    message=msg,
                    recommendation=f"Add a concise business description and allowed values for '{col_name}'.",
                )
            )

        if pii_signals and not is_redacted:
            msg = f"Column '{col_name}' contains unmasked PII/sensitive signals ({', '.join(pii_signals)})."
            warnings.append(msg)
            issues.append(
                ReadinessIssue(
                    code="UNREDACTED_PII",
                    dimension="Governance, PII & Agent Guardrails",
                    severity=Severity.CRITICAL,
                    target=col_name,
                    message=msg,
                    recommendation=f"Mask, tokenize, or exclude '{col_name}' from MCP tool outputs unless authorized by role-based access policy.",
                )
            )

        if row_count > 1 and distinct_count == 1 and non_null:
            msg = f"Column '{col_name}' is constant (only value: '{non_null[0]}')."
            warnings.append(msg)
            issues.append(
                ReadinessIssue(
                    code="CONSTANT_COLUMN",
                    dimension="Schema Hygiene & Type Consistency",
                    severity=Severity.LOW,
                    target=col_name,
                    message=msg,
                    recommendation=f"Verify whether '{col_name}' should be dropped or documented as a fixed partition filter.",
                )
            )

        # Sample up to 3 unique values preserving order
        samples: list[str] = []
        seen_samples: set[str] = set()
        for val in non_null:
            if val not in seen_samples:
                seen_samples.add(val)
                samples.append(val)
            if len(samples) >= 3:
                break

        columns.append(
            ColumnProfile(
                name=col_name,
                inferred_type=inferred_type,
                type_confidence=type_confidence,
                row_count=row_count,
                null_count=null_count,
                null_ratio=null_ratio,
                distinct_count=distinct_count,
                uniqueness_ratio=uniqueness_ratio,
                sample_values=samples,
                detected_formats=detected_formats,
                pii_signals=pii_signals,
                is_cryptic_name=cryptic,
                is_documented=is_documented,
                description=description,
                numeric_stats=numeric_stats,
                warnings=warnings,
            )
        )

    if duplicate_row_count > 0:
        issues.append(
            ReadinessIssue(
                code="DUPLICATE_ROWS",
                dimension="Completeness & Null Integrity",
                severity=Severity.MEDIUM,
                target=dataset_name,
                message=f"Found {duplicate_row_count} exact duplicate row(s), risking double-counted agent aggregations.",
                recommendation="Deduplicate records upstream or enforce primary key uniqueness constraints.",
            )
        )

    if row_list and not pk_candidates:
        issues.append(
            ReadinessIssue(
                code="NO_PRIMARY_KEY_CANDIDATE",
                dimension="Schema Hygiene & Type Consistency",
                severity=Severity.MEDIUM,
                target=dataset_name,
                message="No unique, non-null primary key candidate column was detected.",
                recommendation="Add or designate a unique entity identifier for safe A2A record lookups and joins.",
            )
        )

    return DatasetProfile(
        dataset_name=dataset_name,
        row_count=len(row_list),
        column_count=len(headers),
        duplicate_row_count=duplicate_row_count,
        primary_key_candidates=pk_candidates,
        columns=columns,
        issues=issues,
    )
