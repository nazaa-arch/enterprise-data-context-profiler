# Enterprise Data-Quality & Context Readiness Profiler

[![CI](https://github.com/nazaa-arch/enterprise-data-context-profiler/actions/workflows/ci.yml/badge.svg)](https://github.com/nazaa-arch/enterprise-data-context-profiler/actions/workflows/ci.yml) ![Update](https://img.shields.io/badge/label-update%20%7C%202026--12--19-2ea44f) ![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

A zero-dependency Python profiler and Next.js/TypeScript readiness dashboard that audits **enterprise dataset schemas**, **PII governance**, and **business metric alignment** before connecting data sources to **MCP (Model Context Protocol)** or **A2A (Agent-to-Agent)** workflows.

## Why This Exists

Industry surveys (such as Deloitte's AI ROI findings highlighted by TechTarget) show that **only ~28% of leaders achieve measurable AI ROI**, largely due to **fragmented data quality, undocumented schemas, and conflicting KPI definitions** across teams. Connecting an MCP server or A2A agent directly to raw tables causes silent hallucinations:
- Agents join on non-unique keys or double-count duplicate records.
- Mixed date/currency formats (`2026-01-15` vs `01/22/2026`, `$12,500` vs `4800.50`) break generated SQL filters.
- Cryptic column identifiers (`c_seg_01`) invite LLM guessing.
- Unredacted PII (`customer_email`, `ssn`) leaks through autonomous tool outputs.
- Conflicting business definitions (e.g. Sales `ARR` vs Finance `annual_recurring_revenue`) make multi-agent answers contradict each other.

**`enterprise-data-context-profiler`** acts as a pre-flight readiness gate—producing a weighted **0–100 Readiness Score**, a connection tier (`READY`, `CONDITIONAL`, or `NOT_READY`), actionable remediations, and a machine-readable **MCP Context Contract** (`mcp-context-v1`).

## Key Features

- **Pure Python Stdlib Core (`context_profiler`)**: Runs out of the box on Python 3.10+ with **zero pip dependencies**.
- **Schema & Type Consistency Profiler**: Infers column types (`integer`, `float`, `currency`, `date`, `datetime`, `email`, `uuid`, `boolean`, `string`) with confidence ratios, numeric summary stats (`min`, `max`, `mean`, `median`, `stddev`), and multi-format drift detection.
- **Semantic & PII Guardrails**: Flags cryptic undocumented column names, missing manifest coverage, duplicate rows, missing primary key candidates, and unmasked PII signals (`email`, `phone`, `ssn`, `salary`, `token`).
- **Business Metric & Conflict Auditor**: Cross-checks declared KPIs (`context_manifest.json`) against actual columns for schema drift, non-numeric aggregation mismatches, missing ownership/grain, and **conflicting definitions across aliases or departments**.
- **Weighted Readiness Scoring & CI Gate**: Computes a 5-dimension weighted score and supports `--fail-below <score>` for CI/CD pipelines.
- **Next.js + TypeScript Interactive Starter UI**: Client-side dashboard mirroring the core scoring engine with live CSV/manifest editing, dimension progress bars, severity filters, and one-click MCP Context Contract JSON export.

## Architecture

```text
enterprise-data-context-profiler/
├── context_profiler/          # Pure Python stdlib package
│   ├── models.py              # Typed dataclasses (ColumnProfile, MetricConflict, AuditReport)
│   ├── schema_profiler.py     # CSV/JSON/JSONL loader, type inference, format drift & PII checks
│   ├── metric_auditor.py      # Metric-schema drift & cross-domain KPI conflict detection
│   ├── readiness.py           # 5-dimension scoring engine & MCP Context Contract builder
│   ├── reporters.py           # Text, JSON, and Markdown audit formatters
│   ├── cli.py                 # CLI entrypoint (`profile`, `demo`)
│   └── __main__.py            # `python -m context_profiler` support
├── examples/                  # Sample dirty & governed datasets + context manifests
├── tests/                     # Comprehensive Python `unittest` suite
├── src/                       # Next.js App Router + TypeScript starter dashboard
│   ├── lib/profiler.ts        # TypeScript mirror of the schema/metric readiness engine
│   ├── lib/sampleData.ts      # Built-in dirty vs governed scenarios
│   └── app/page.tsx           # Interactive readiness dashboard UI
├── package.json
├── pyproject.toml
└── LICENSE
```

### Readiness Scoring Dimensions

| Dimension | Weight | What It Evaluates |
|---|---:|---|
| Schema Hygiene & Type Consistency | 25% | Type confidence, format drift (dates/currency), PK candidates |
| Completeness & Null Integrity | 20% | Null/placeholder ratios (`N/A`, `TBD`, empty), duplicate rows |
| Semantic Clarity & Documentation | 20% | Cryptic column identifiers, manifest description coverage |
| Business Metric Alignment | 20% | Schema drift, numeric type compatibility, KPI definition conflicts |
| Governance, PII & Agent Guardrails | 15% | Unredacted PII signals, dataset/metric ownership accountability |

**Tiers:**
- `READY` (`>= 85` and zero `critical` issues): Safe for autonomous MCP/A2A read access.
- `CONDITIONAL` (`>= 65`): Restrict to human-in-the-loop sandbox mode until remediated.
- `NOT_READY` (`< 65` or `critical` empty/blocking issues): Block agent connection.

## Installation & Quick Start

### Python CLI (Zero Dependencies)

Requires Python 3.10+. No `pip install` needed:

```bash
# Run the built-in enterprise demo audit
python -m context_profiler demo

# Profile your own CSV/JSON/JSONL dataset with a context manifest
python -m context_profiler profile examples/enterprise_revenue.csv --manifest examples/context_manifest.json

# Output Markdown report to a file
python -m context_profiler profile examples/clean_orders.csv -m examples/clean_manifest.json -f markdown -o audit_report.md

# Use as a CI/CD pre-flight gate (exits with code 2 if score < 85)
python -m context_profiler profile examples/clean_orders.csv -m examples/clean_manifest.json --fail-below 85 --format json
```

Optional editable install if you want the `context-profiler` console script:

```bash
pip install -e .
context-profiler demo
```

### Python API Example

```python
from context_profiler import format_markdown, profile_and_audit

report = profile_and_audit(
    "examples/enterprise_revenue.csv",
    "examples/context_manifest.json",
)
print(report.overall_score, report.readiness_tier.value)
print(format_markdown(report))
```

### Running the Python Test Suite

```bash
python -m unittest discover -s tests -v
```

### Next.js / TypeScript Dashboard Starter

```bash
npm install
npm run dev
```

Open `http://localhost:3000` to test datasets, edit `context_manifest.json`, inspect dimension breakdowns, and export `mcp-context-v1` contracts.

## License

MIT License — Copyright (c) 2026 Muhammad Naza Firmansyah. See [LICENSE](LICENSE).
