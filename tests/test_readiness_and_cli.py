"""Tests for readiness scoring, reporters, and CLI."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from context_profiler.cli import main as cli_main
from context_profiler.models import ReadinessTier
from context_profiler.readiness import profile_and_audit
from context_profiler.reporters import format_json, format_markdown, format_text

REPO_ROOT = Path(__file__).resolve().parent.parent


class ReadinessAndCliTests(unittest.TestCase):
    def test_dirty_example_scores_not_ready(self) -> None:
        report = profile_and_audit(
            REPO_ROOT / "examples" / "enterprise_revenue.csv",
            REPO_ROOT / "examples" / "context_manifest.json",
        )
        self.assertEqual(report.readiness_tier, ReadinessTier.NOT_READY)
        self.assertLess(report.overall_score, 65.0)
        self.assertGreaterEqual(len(report.metric_conflicts), 1)
        self.assertEqual(report.mcp_context_contract["agent_access_mode"], "blocked")
        self.assertIn("customer_email", report.mcp_context_contract["redacted_or_restricted_columns"])

    def test_clean_example_scores_ready(self) -> None:
        report = profile_and_audit(
            REPO_ROOT / "examples" / "clean_orders.csv",
            REPO_ROOT / "examples" / "clean_manifest.json",
        )
        self.assertEqual(report.readiness_tier, ReadinessTier.READY)
        self.assertGreaterEqual(report.overall_score, 85.0)
        self.assertEqual(report.metric_conflicts, [])
        self.assertEqual(report.mcp_context_contract["agent_access_mode"], "autonomous_read")

    def test_reporters_emit_valid_outputs(self) -> None:
        report = profile_and_audit(
            REPO_ROOT / "examples" / "clean_orders.csv",
            REPO_ROOT / "examples" / "clean_manifest.json",
        )
        parsed = json.loads(format_json(report))
        self.assertEqual(parsed["readiness_tier"], "READY")

        md = format_markdown(report)
        self.assertIn("# MCP/A2A Data-Quality & Context Readiness Report", md)
        self.assertIn("## Dimension Breakdown", md)

        txt = format_text(report)
        self.assertIn("MCP/A2A Context Readiness Audit", txt)

    def test_cli_demo_and_fail_below_gate(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            exit_code = cli_main(["demo", "--format", "json"])
        self.assertEqual(exit_code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["readiness_tier"], "NOT_READY")

        # Clean dataset passes --fail-below 85
        with contextlib.redirect_stdout(io.StringIO()):
            pass_code = cli_main(
                [
                    "profile",
                    str(REPO_ROOT / "examples" / "clean_orders.csv"),
                    "--manifest",
                    str(REPO_ROOT / "examples" / "clean_manifest.json"),
                    "--fail-below",
                    "85",
                ]
            )
        self.assertEqual(pass_code, 0)

        # Dirty dataset fails --fail-below 85 with exit code 2
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "report.md"
            fail_code = cli_main(
                [
                    "profile",
                    str(REPO_ROOT / "examples" / "enterprise_revenue.csv"),
                    "--manifest",
                    str(REPO_ROOT / "examples" / "context_manifest.json"),
                    "--format",
                    "markdown",
                    "--output",
                    str(out_file),
                    "--fail-below",
                    "85",
                ]
            )
            self.assertEqual(fail_code, 2)
            self.assertTrue(out_file.exists())
            self.assertIn("NOT_READY", out_file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
