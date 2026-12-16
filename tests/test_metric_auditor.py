"""Tests for metric_auditor module."""

from __future__ import annotations

import unittest

from context_profiler.metric_auditor import audit_metrics, parse_metrics
from context_profiler.schema_profiler import profile_dataset


class MetricAuditorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = profile_dataset(
            rows=[
                {"order_id": "1", "revenue": "100.00", "status_label": "paid"},
                {"order_id": "2", "revenue": "250.00", "status_label": "paid"},
            ],
            dataset_name="orders",
        )

    def test_detects_schema_drift_and_type_mismatch(self) -> None:
        metrics = parse_metrics(
            [
                {
                    "name": "net_revenue",
                    "formula": "SUM(missing_col)",
                    "source_columns": ["missing_col"],
                    "grain": "monthly",
                    "unit": "USD",
                    "owner": "finance",
                },
                {
                    "name": "avg_status",
                    "formula": "AVG(status_label)",
                    "source_columns": ["status_label"],
                    "grain": "daily",
                    "owner": "ops",
                },
            ]
        )
        conflicts, issues = audit_metrics(self.profile, metrics)
        self.assertEqual(conflicts, [])
        codes = {i.code for i in issues}
        self.assertIn("METRIC_SCHEMA_DRIFT", codes)
        self.assertIn("METRIC_TYPE_MISMATCH", codes)

    def test_detects_conflicting_definitions_across_aliases(self) -> None:
        metrics = parse_metrics(
            [
                {
                    "name": "ARR",
                    "aliases": ["annual_recurring_revenue"],
                    "formula": "SUM(revenue) * 12",
                    "source_columns": ["revenue"],
                    "grain": "monthly",
                    "unit": "USD",
                    "owner": "RevOps",
                    "domain": "sales",
                    "filters": "tier = 'ENT'",
                },
                {
                    "name": "annual_recurring_revenue",
                    "formula": "SUM(revenue) * 4",
                    "source_columns": ["revenue"],
                    "grain": "quarterly",
                    "unit": "USD",
                    "owner": "",
                    "domain": "finance",
                    "filters": "tier = 'ALL'",
                },
            ]
        )
        conflicts, issues = audit_metrics(self.profile, metrics)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0].metric_key, "annual_recurring_revenue")
        codes = {i.code for i in issues}
        self.assertIn("CONFLICTING_METRIC_DEFINITION", codes)
        self.assertIn("UNOWNED_METRIC", codes)

    def test_clean_metrics_produce_no_issues(self) -> None:
        metrics = parse_metrics(
            [
                {
                    "name": "total_revenue",
                    "formula": "SUM(revenue)",
                    "source_columns": ["revenue"],
                    "grain": "daily",
                    "unit": "USD",
                    "owner": "finance-team",
                }
            ]
        )
        conflicts, issues = audit_metrics(self.profile, metrics)
        self.assertEqual(conflicts, [])
        self.assertEqual(issues, [])


if __name__ == "__main__":
    unittest.main()
