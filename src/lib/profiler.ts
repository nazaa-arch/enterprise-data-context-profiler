export type Severity = "critical" | "high" | "medium" | "low";
export type ReadinessTier = "READY" | "CONDITIONAL" | "NOT_READY";

export interface MetricDefinition {
  name: string;
  formula: string;
  source_columns: string[];
  grain?: string;
  unit?: string;
  owner?: string;
  aliases?: string[];
  filters?: string;
  domain?: string;
}

export interface ContextManifest {
  dataset_name?: string;
  owner?: string;
  columns?: Record<string, { description?: string; redacted?: boolean }>;
  pii_allowlist?: string[];
  metrics?: MetricDefinition[];
}

export interface ReadinessIssue {
  code: string;
  dimension: string;
  severity: Severity;
  target: string;
  message: string;
  recommendation: string;
}

export interface ColumnProfile {
  name: string;
  inferredType: string;
  typeConfidence: number;
  rowCount: number;
  nullCount: number;
  nullRatio: number;
  distinctCount: number;
  sampleValues: string[];
  detectedFormats: string[];
  piiSignals: string[];
  isCrypticName: boolean;
  isDocumented: boolean;
  description: string;
}

export interface MetricConflict {
  metricKey: string;
  definitions: MetricDefinition[];
  conflictReasons: string[];
}

export interface DimensionScore {
  name: string;
  weight: number;
  score: number;
  weightedContribution: number;
  summary: string;
}

export interface AuditReport {
  datasetName: string;
  rowCount: number;
  columnCount: number;
  duplicateRowCount: number;
  primaryKeyCandidates: string[];
  overallScore: number;
  readinessTier: ReadinessTier;
  dimensions: DimensionScore[];
  columns: ColumnProfile[];
  metricConflicts: MetricConflict[];
  issues: ReadinessIssue[];
  recommendations: string[];
  mcpContextContract: Record<string, unknown>;
}

const NULL_TOKENS = new Set([
  "",
  "null",
  "none",
  "na",
  "n/a",
  "nan",
  "nil",
  "tbd",
  "unknown",
  "-",
]);
const BOOL_TOKENS = new Set(["true", "false", "yes", "no", "y", "n", "0", "1"]);
const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const INT_RE = /^[+-]?\d+$/;
const FLOAT_RE = /^[+-]?(?:\d+\.\d+|\d+\.|\.\d+|\d+)(?:[eE][+-]?\d+)?$/;
const CURRENCY_RE = /^(?:[$€£¥]|USD|EUR|IDR|Rp)\s*[+-]?\d[\d,]*(?:\.\d+)?$/i;
const CRYPTIC_RE = /^(?:col|fld|field|attr|var|val|f|c|v|x|y|z|tmp|misc|col_?\d+|attr_?[a-z0-9]+|[a-z]{1,2}_?\d{1,3}|[a-z]_[a-z0-9]{1,4}_\d+)$/i;

const DATE_PATTERNS: Array<[string, RegExp]> = [
  ["ISO-8601 Date (YYYY-MM-DD)", /^\d{4}-\d{2}-\d{2}$/],
  ["US Slash Date (MM/DD/YYYY)", /^\d{1,2}\/\d{1,2}\/\d{4}$/],
  ["EU Dash Date (DD-MM-YYYY)", /^\d{2}-\d{2}-\d{4}$/],
  ["ISO-8601 Datetime", /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?/],
];

const PII_KEYWORDS: Record<string, string> = {
  email: "email_address",
  mail: "email_address",
  phone: "phone_number",
  mobile: "phone_number",
  ssn: "national_id",
  nik: "national_id",
  salary: "compensation",
  address: "street_address",
  password: "secret_credential",
  token: "secret_credential",
};

const DIMENSION_WEIGHTS: Record<string, number> = {
  "Schema Hygiene & Type Consistency": 0.25,
  "Completeness & Null Integrity": 0.2,
  "Semantic Clarity & Documentation": 0.2,
  "Business Metric Alignment": 0.2,
  "Governance, PII & Agent Guardrails": 0.15,
};

const SEVERITY_PENALTIES: Record<Severity, number> = {
  critical: 28,
  high: 16,
  medium: 9,
  low: 4,
};

const SEVERITY_RANK: Record<Severity, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

export function parseCsvText(csvText: string): { headers: string[]; rows: Record<string, string>[] } {
  const lines = csvText
    .replace(/\r\n/g, "\n")
    .split("\n")
    .filter((line) => line.trim().length > 0);
  if (lines.length === 0) return { headers: [], rows: [] };

  const parseLine = (line: string): string[] => {
    const cells: string[] = [];
    let current = "";
    let inQuotes = false;
    for (let i = 0; i < line.length; i += 1) {
      const ch = line[i];
      if (ch === '"') {
        if (inQuotes && line[i + 1] === '"') {
          current += '"';
          i += 1;
        } else {
          inQuotes = !inQuotes;
        }
      } else if (ch === "," && !inQuotes) {
        cells.push(current.trim());
        current = "";
      } else {
        current += ch;
      }
    }
    cells.push(current.trim());
    return cells;
  };

  const headers = parseLine(lines[0]);
  const rows = lines.slice(1).map((line) => {
    const values = parseLine(line);
    const row: Record<string, string> = {};
    headers.forEach((h, idx) => {
      row[h] = values[idx] ?? "";
    });
    return row;
  });

  return { headers, rows };
}

function isNullValue(val: unknown): boolean {
  if (val === null || val === undefined) return true;
  return NULL_TOKENS.has(String(val).trim().toLowerCase());
}

function classifyScalar(text: string): { type: string; format?: string } {
  if (UUID_RE.test(text)) return { type: "uuid" };
  if (EMAIL_RE.test(text)) return { type: "email" };
  for (const [label, pattern] of DATE_PATTERNS) {
    if (pattern.test(text)) {
      return {
        type: label.includes("Datetime") ? "datetime" : "date",
        format: label,
      };
    }
  }
  if (BOOL_TOKENS.has(text.toLowerCase())) return { type: "boolean" };
  if (INT_RE.test(text)) return { type: "integer" };
  if (FLOAT_RE.test(text)) return { type: "float" };
  if (CURRENCY_RE.test(text)) return { type: "currency", format: "Currency" };
  return { type: "string" };
}

export function auditCsvDataset(
  csvText: string,
  manifest: ContextManifest = {}
): AuditReport {
  const { headers, rows } = parseCsvText(csvText);
  const datasetName = manifest.dataset_name || "uploaded_dataset";
  const colMeta = manifest.columns || {};
  const allowlist = new Set(manifest.pii_allowlist || []);
  const issues: ReadinessIssue[] = [];

  const rowSignatures = new Map<string, number>();
  for (const row of rows) {
    const sig = headers.map((h) => (isNullValue(row[h]) ? "" : String(row[h]).trim())).join("\u0001");
    rowSignatures.set(sig, (rowSignatures.get(sig) || 0) + 1);
  }
  let duplicateRowCount = 0;
  for (const count of rowSignatures.values()) {
    if (count > 1) duplicateRowCount += count - 1;
  }

  if (rows.length === 0) {
    issues.push({
      code: "EMPTY_DATASET",
      dimension: "Completeness & Null Integrity",
      severity: "critical",
      target: datasetName,
      message: "Dataset contains 0 rows; MCP/A2A agents cannot ground answers on empty data.",
      recommendation: "Load non-empty records or verify upstream ETL ingestion before exposing this dataset.",
    });
  }

  const primaryKeyCandidates: string[] = [];
  const columns: ColumnProfile[] = headers.map((colName) => {
    const rawVals = rows.map((r) => r[colName]);
    const nonNull = rawVals.filter((v) => !isNullValue(v)).map((v) => String(v).trim());
    const nullCount = rawVals.length - nonNull.length;
    const nullRatio = rawVals.length > 0 ? nullCount / rawVals.length : 1;
    const distinctSet = new Set(nonNull);

    const typeCounts = new Map<string, number>();
    const formatSet = new Set<string>();
    for (const val of nonNull) {
      const classified = classifyScalar(val);
      typeCounts.set(classified.type, (typeCounts.get(classified.type) || 0) + 1);
      if (classified.format) formatSet.add(classified.format);
    }

    let inferredType = "empty";
    let dominantCount = 0;
    for (const [k, v] of typeCounts.entries()) {
      if (v > dominantCount) {
        inferredType = k;
        dominantCount = v;
      }
    }
    const typeConfidence = nonNull.length > 0 ? dominantCount / nonNull.length : 0;

    const piiSignals = new Set<string>();
    const lowerName = colName.toLowerCase();
    for (const [kw, sig] of Object.entries(PII_KEYWORDS)) {
      if (lowerName.includes(kw)) piiSignals.add(sig);
    }
    if (inferredType === "email") piiSignals.add("email_address");

    const isCrypticName = colName.trim().length <= 2 || CRYPTIC_RE.test(colName.trim());
    const meta = colMeta[colName] || {};
    const description = (meta.description || "").trim();
    const isDocumented = description.length > 0;
    const isRedacted = Boolean(meta.redacted) || allowlist.has(colName);

    if (rows.length > 0 && nullCount === 0 && distinctSet.size === rows.length) {
      if (lowerName.includes("id") || ["uuid", "integer", "string"].includes(inferredType)) {
        primaryKeyCandidates.push(colName);
      }
    }

    if (rows.length > 0 && nullRatio > 0.3) {
      issues.push({
        code: "HIGH_NULL_RATIO",
        dimension: "Completeness & Null Integrity",
        severity: nullRatio > 0.6 ? "high" : "medium",
        target: colName,
        message: `Column '${colName}' has ${Math.round(nullRatio * 100)}% missing/placeholder values.`,
        recommendation: `Backfill '${colName}' or document explicit null-handling rules in the MCP schema contract.`,
      });
    }

    if (nonNull.length > 0 && typeConfidence < 0.9) {
      issues.push({
        code: "MIXED_COLUMN_TYPES",
        dimension: "Schema Hygiene & Type Consistency",
        severity: "high",
        target: colName,
        message: `Column '${colName}' has mixed types (dominant '${inferredType}' at ${Math.round(typeConfidence * 100)}%).`,
        recommendation: `Normalize '${colName}' to a single strict data type before exposing schemas to agents.`,
      });
    }

    if (formatSet.size > 1) {
      issues.push({
        code: "FORMAT_DRIFT",
        dimension: "Schema Hygiene & Type Consistency",
        severity: "high",
        target: colName,
        message: `Column '${colName}' mixes multiple formats: ${Array.from(formatSet).join(", ")}.`,
        recommendation: `Standardize '${colName}' (e.g. ISO-8601 dates or unified currency) to prevent filter drift.`,
      });
    }

    if (isCrypticName && !isDocumented) {
      issues.push({
        code: "CRYPTIC_COLUMN_NAME",
        dimension: "Semantic Clarity & Documentation",
        severity: "high",
        target: colName,
        message: `Column '${colName}' has a cryptic identifier and no semantic description.`,
        recommendation: `Rename '${colName}' or add a business description in context_manifest.json.`,
      });
    }

    if (piiSignals.size > 0 && !isRedacted) {
      issues.push({
        code: "UNREDACTED_PII",
        dimension: "Governance, PII & Agent Guardrails",
        severity: "critical",
        target: colName,
        message: `Column '${colName}' exposes unmasked PII (${Array.from(piiSignals).join(", ")}).`,
        recommendation: `Mask, tokenize, or exclude '${colName}' from MCP tool outputs unless authorized.`,
      });
    }

    return {
      name: colName,
      inferredType,
      typeConfidence,
      rowCount: rawVals.length,
      nullCount,
      nullRatio,
      distinctCount: distinctSet.size,
      sampleValues: Array.from(distinctSet).slice(0, 3),
      detectedFormats: Array.from(formatSet),
      piiSignals: Array.from(piiSignals).sort(),
      isCrypticName,
      isDocumented,
      description,
    };
  });

  if (duplicateRowCount > 0) {
    issues.push({
      code: "DUPLICATE_ROWS",
      dimension: "Completeness & Null Integrity",
      severity: "medium",
      target: datasetName,
      message: `Found ${duplicateRowCount} exact duplicate row(s), risking double-counted agent aggregations.`,
      recommendation: "Deduplicate records upstream or enforce primary key uniqueness constraints.",
    });
  }

  // Metric audit & conflict detection
  const metrics = manifest.metrics || [];
  const colNames = new Set(headers);
  const buckets = new Map<string, MetricDefinition[]>();
  const metricConflicts: MetricConflict[] = [];

  if (metrics.length === 0) {
    issues.push({
      code: "NO_METRIC_DEFINITIONS",
      dimension: "Business Metric Alignment",
      severity: "medium",
      target: datasetName,
      message: "No business metric definitions or semantic contracts were supplied.",
      recommendation: "Provide a metrics list in context_manifest.json so MCP/A2A agents compute KPIs consistently.",
    });
  } else {
    for (const metric of metrics) {
      const keys = [metric.name.trim().toLowerCase(), ...(metric.aliases || []).map((a) => a.trim().toLowerCase())];
      for (const key of keys) {
        if (!key) continue;
        const list = buckets.get(key) || [];
        if (!list.includes(metric)) list.push(metric);
        buckets.set(key, list);
      }

      const missing = (metric.source_columns || []).filter((c) => !colNames.has(c));
      if (missing.length > 0) {
        issues.push({
          code: "METRIC_SCHEMA_DRIFT",
          dimension: "Business Metric Alignment",
          severity: "critical",
          target: metric.name,
          message: `Metric '${metric.name}' references missing column(s): ${missing.join(", ")}.`,
          recommendation: `Update '${metric.name}' source_columns or fix upstream schema drift before agent deployment.`,
        });
      }

      if (!metric.owner) {
        issues.push({
          code: "UNOWNED_METRIC",
          dimension: "Governance, PII & Agent Guardrails",
          severity: "medium",
          target: metric.name,
          message: `Metric '${metric.name}' has no assigned data steward or owner.`,
          recommendation: `Assign an owner for '${metric.name}' to establish accountability.`,
        });
      }

      if (!metric.grain) {
        issues.push({
          code: "AMBIGUOUS_METRIC_GRAIN",
          dimension: "Business Metric Alignment",
          severity: "medium",
          target: metric.name,
          message: `Metric '${metric.name}' lacks explicit grain metadata.`,
          recommendation: `Specify explicit time grain (e.g. 'monthly') for '${metric.name}'.`,
        });
      }
    }

    const seenConflictKeys = new Set<string>();
    for (const [key, defs] of buckets.entries()) {
      if (defs.length < 2) continue;
      const formulas = new Set(defs.map((d) => d.formula.trim().toLowerCase()));
      const grains = new Set(defs.map((d) => (d.grain || "").trim().toLowerCase()).filter(Boolean));
      const filters = new Set(defs.map((d) => (d.filters || "").trim().toLowerCase()));
      const reasons: string[] = [];
      if (formulas.size > 1) reasons.push("conflicting formulas");
      if (grains.size > 1) reasons.push("conflicting time grains");
      if (filters.size > 1) reasons.push("conflicting filter scopes");

      if (reasons.length > 0) {
        const sig = defs.map((d) => `${d.name}:${d.formula}`).sort().join("|");
        if (seenConflictKeys.has(sig)) continue;
        seenConflictKeys.add(sig);

        metricConflicts.push({ metricKey: key, definitions: defs, conflictReasons: reasons });
        issues.push({
          code: "CONFLICTING_METRIC_DEFINITION",
          dimension: "Business Metric Alignment",
          severity: "critical",
          target: key,
          message: `Metric '${key}' has conflicting definitions: ${reasons.join(", ")}.`,
          recommendation: `Consolidate '${key}' into a single canonical semantic definition before exposing to MCP/A2A agents.`,
        });
      }
    }
  }

  issues.sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity]);

  const penalties: Record<string, number> = Object.fromEntries(Object.keys(DIMENSION_WEIGHTS).map((k) => [k, 0]));
  for (const issue of issues) {
    if (issue.dimension in penalties) penalties[issue.dimension] += SEVERITY_PENALTIES[issue.severity];
  }

  const avgNullRatio = columns.length > 0 ? columns.reduce((acc, c) => acc + c.nullRatio, 0) / columns.length : 1;
  const docRatio = columns.length > 0 ? columns.filter((c) => c.isDocumented).length / columns.length : 0;
  const avgTypeConf = columns.length > 0 ? columns.reduce((acc, c) => acc + c.typeConfidence, 0) / columns.length : 0;

  const baseScores: Record<string, number> = {
    "Schema Hygiene & Type Consistency": 100 * avgTypeConf,
    "Completeness & Null Integrity": 100 * (1 - avgNullRatio),
    "Semantic Clarity & Documentation": 60 + 40 * docRatio,
    "Business Metric Alignment": metrics.length > 0 ? 100 : 70,
    "Governance, PII & Agent Guardrails": 100,
  };

  const dimensions: DimensionScore[] = Object.entries(DIMENSION_WEIGHTS).map(([name, weight]) => {
    const score = Math.max(0, Math.min(100, baseScores[name] - penalties[name]));
    const dimIssues = issues.filter((i) => i.dimension === name);
    return {
      name,
      weight,
      score,
      weightedContribution: score * weight,
      summary: dimIssues.length === 0 ? "Healthy — no blocking issues." : `${dimIssues.length} issue(s) detected.`,
    };
  });

  const overallScore = Math.max(0, Math.min(100, dimensions.reduce((acc, d) => acc + d.weightedContribution, 0)));
  const hasCritical = issues.some((i) => i.severity === "critical");
  const readinessTier: ReadinessTier =
    overallScore >= 85 && !hasCritical
      ? "READY"
      : overallScore >= 65 && !issues.some((i) => i.code === "EMPTY_DATASET")
        ? "CONDITIONAL"
        : "NOT_READY";

  const recommendations = Array.from(new Set(issues.map((i) => i.recommendation)));

  const mcpContextContract = {
    contract_version: "mcp-context-v1",
    dataset: datasetName,
    readiness_tier: readinessTier,
    readiness_score: Number(overallScore.toFixed(2)),
    primary_keys: primaryKeyCandidates,
    agent_access_mode:
      readinessTier === "READY"
        ? "autonomous_read"
        : readinessTier === "CONDITIONAL"
          ? "human_in_the_loop_sandbox"
          : "blocked",
    redacted_or_restricted_columns: columns.filter((c) => c.piiSignals.length > 0).map((c) => c.name),
  };

  return {
    datasetName,
    rowCount: rows.length,
    columnCount: headers.length,
    duplicateRowCount,
    primaryKeyCandidates,
    overallScore,
    readinessTier,
    dimensions,
    columns,
    metricConflicts,
    issues,
    recommendations,
    mcpContextContract,
  };
}
