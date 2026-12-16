"""Command-line interface for enterprise-data-context-profiler."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from .metric_auditor import parse_metrics
from .readiness import evaluate_readiness, profile_and_audit
from .reporters import format_json, format_markdown, format_text
from .schema_profiler import profile_dataset

DEMO_ROWS = [
    {
        "order_id": "ORD-1001",
        "c_seg_01": "ENT",
        "order_date": "2026-01-15",
        "gross_amount": "$12,500.00",
        "customer_email": "alice@acme.io",
        "region": "NA",
    },
    {
        "order_id": "ORD-1002",
        "c_seg_01": "SMB",
        "order_date": "01/22/2026",
        "gross_amount": "4800.50",
        "customer_email": "bob@northstar.co",
        "region": "EMEA",
    },
    {
        "order_id": "ORD-1002",
        "c_seg_01": "SMB",
        "order_date": "01/22/2026",
        "gross_amount": "4800.50",
        "customer_email": "bob@northstar.co",
        "region": "EMEA",
    },
    {
        "order_id": "ORD-1004",
        "c_seg_01": "N/A",
        "order_date": "2026-02-03",
        "gross_amount": "TBD",
        "customer_email": "carol@globex.com",
        "region": "",
    },
]

DEMO_MANIFEST = {
    "dataset_name": "enterprise_revenue_demo",
    "owner": "",
    "columns": {
        "order_id": {"description": "Unique sales order identifier"},
        "order_date": {"description": "Order booking date"},
    },
    "metrics": [
        {
            "name": "ARR",
            "aliases": ["annual_recurring_revenue"],
            "formula": "SUM(gross_amount) * 12",
            "source_columns": ["gross_amount"],
            "grain": "monthly",
            "unit": "USD",
            "owner": "RevOps",
            "domain": "sales",
            "filters": "c_seg_01 = 'ENT'",
        },
        {
            "name": "annual_recurring_revenue",
            "formula": "SUM(net_amount) * 12",
            "source_columns": ["net_amount"],
            "grain": "quarterly",
            "unit": "USD",
            "owner": "",
            "domain": "finance",
            "filters": "status = 'closed_won'",
        },
    ],
}


def _render(report, fmt: str) -> str:
    if fmt == "json":
        return format_json(report)
    if fmt == "markdown":
        return format_markdown(report)
    return format_text(report)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="context-profiler",
        description="Audit enterprise dataset schemas and business metrics before connecting MCP/A2A agents.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    profile_cmd = subparsers.add_parser(
        "profile",
        help="Profile a CSV/JSON/JSONL dataset and optional context manifest.",
    )
    profile_cmd.add_argument("dataset", help="Path to CSV, JSON, or JSONL dataset file.")
    profile_cmd.add_argument(
        "-m",
        "--manifest",
        help="Optional path to context_manifest.json defining column docs and business metrics.",
    )
    profile_cmd.add_argument(
        "-f",
        "--format",
        choices=["text", "json", "markdown"],
        default="text",
        help="Output format (default: text).",
    )
    profile_cmd.add_argument(
        "-o",
        "--output",
        help="Optional file path to write the rendered audit report.",
    )
    profile_cmd.add_argument(
        "--fail-below",
        type=float,
        default=None,
        help="Exit with code 2 if overall readiness score is below this threshold (e.g., 85).",
    )

    demo_cmd = subparsers.add_parser(
        "demo",
        help="Run a built-in demonstration audit on a sample enterprise dataset with metric conflicts.",
    )
    demo_cmd.add_argument(
        "-f",
        "--format",
        choices=["text", "json", "markdown"],
        default="text",
        help="Output format (default: text).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "demo":
        repo_example_csv = Path(__file__).resolve().parent.parent / "examples" / "enterprise_revenue.csv"
        repo_example_manifest = Path(__file__).resolve().parent.parent / "examples" / "context_manifest.json"
        if repo_example_csv.exists() and repo_example_manifest.exists():
            report = profile_and_audit(repo_example_csv, repo_example_manifest)
        else:
            ds_profile = profile_dataset(
                rows=DEMO_ROWS,
                dataset_name=DEMO_MANIFEST["dataset_name"],
                column_metadata=DEMO_MANIFEST["columns"],
            )
            report = evaluate_readiness(
                dataset_profile=ds_profile,
                metrics=parse_metrics(DEMO_MANIFEST["metrics"]),
                manifest=DEMO_MANIFEST,
            )
        print(_render(report, args.format))
        return 0

    if args.command == "profile":
        try:
            report = profile_and_audit(args.dataset, args.manifest)
        except (FileNotFoundError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        rendered = _render(report, args.format)
        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(rendered + "\n", encoding="utf-8")
        else:
            print(rendered)

        if args.fail_below is not None and report.overall_score < args.fail_below:
            return 2
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
