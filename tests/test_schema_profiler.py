"""Tests for schema_profiler module."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from context_profiler.schema_profiler import load_rows, profile_dataset


class SchemaProfilerTests(unittest.TestCase):
    def test_infers_types_stats_and_pk_candidates(self) -> None:
        rows = [
            {"order_id": "101", "amount": "100.50", "is_paid": "true", "created_at": "2026-01-01"},
            {"order_id": "102", "amount": "200.50", "is_paid": "false", "created_at": "2026-01-02"},
            {"order_id": "103", "amount": "300.00", "is_paid": "true", "created_at": "2026-01-03"},
        ]
        profile = profile_dataset(rows, dataset_name="orders")
        self.assertEqual(profile.row_count, 3)
        self.assertEqual(profile.column_count, 4)
        self.assertEqual(profile.duplicate_row_count, 0)
        self.assertEqual(profile.primary_key_candidates, ["order_id"])

        by_name = {c.name: c for c in profile.columns}
        self.assertEqual(by_name["order_id"].inferred_type, "integer")
        self.assertEqual(by_name["amount"].inferred_type, "float")
        self.assertIsNotNone(by_name["amount"].numeric_stats)
        self.assertAlmostEqual(by_name["amount"].numeric_stats.mean, 200.3333, places=3)
        self.assertEqual(by_name["is_paid"].inferred_type, "boolean")
        self.assertEqual(by_name["created_at"].inferred_type, "date")

    def test_detects_format_drift_cryptic_names_pii_and_duplicates(self) -> None:
        rows = [
            {"c_seg_01": "ENT", "order_date": "2026-01-15", "customer_email": "a@acme.io", "notes": "TBD"},
            {"c_seg_01": "ENT", "order_date": "2026-01-15", "customer_email": "a@acme.io", "notes": "TBD"},
            {"c_seg_01": "SMB", "order_date": "01/20/2026", "customer_email": "b@acme.io", "notes": "N/A"},
            {"c_seg_01": "SMB", "order_date": "2026-02-01", "customer_email": "c@acme.io", "notes": ""},
        ]
        profile = profile_dataset(rows, dataset_name="dirty")
        issue_codes = {issue.code for issue in profile.issues}

        self.assertEqual(profile.duplicate_row_count, 1)
        self.assertIn("FORMAT_DRIFT", issue_codes)
        self.assertIn("CRYPTIC_COLUMN_NAME", issue_codes)
        self.assertIn("UNREDACTED_PII", issue_codes)
        self.assertIn("HIGH_NULL_RATIO", issue_codes)
        self.assertIn("DUPLICATE_ROWS", issue_codes)
        self.assertIn("NO_PRIMARY_KEY_CANDIDATE", issue_codes)

    def test_pii_allowlist_and_documented_cryptic_name_suppress_warnings(self) -> None:
        rows = [
            {"id": "1", "x1": "alpha", "customer_email": "a@acme.io"},
            {"id": "2", "x1": "beta", "customer_email": "b@acme.io"},
        ]
        meta = {
            "id": {"description": "Primary key"},
            "x1": {"description": "Internal cohort code"},
            "customer_email": {"description": "Masked email", "redacted": True},
        }
        profile = profile_dataset(rows, dataset_name="governed", column_metadata=meta)
        issue_codes = {issue.code for issue in profile.issues}
        self.assertNotIn("CRYPTIC_COLUMN_NAME", issue_codes)
        self.assertNotIn("UNREDACTED_PII", issue_codes)

    def test_empty_dataset_flags_critical_issue(self) -> None:
        profile = profile_dataset([], dataset_name="empty_tbl", headers=["id", "name"])
        self.assertEqual(profile.row_count, 0)
        self.assertEqual(profile.issues[0].code, "EMPTY_DATASET")

    def test_load_rows_supports_csv_json_and_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            csv_file = tmp_path / "sample.csv"
            csv_file.write_text("id,val\n1,10\n2,20\n", encoding="utf-8")
            rows_csv, hdrs_csv = load_rows(csv_file)
            self.assertEqual(hdrs_csv, ["id", "val"])
            self.assertEqual(len(rows_csv), 2)

            json_file = tmp_path / "sample.json"
            json_file.write_text(json.dumps([{"id": 1, "name": "Alpha"}, {"id": 2, "name": "Beta"}]), encoding="utf-8")
            rows_json, hdrs_json = load_rows(json_file)
            self.assertEqual(hdrs_json, ["id", "name"])
            self.assertEqual(len(rows_json), 2)

            jsonl_file = tmp_path / "sample.jsonl"
            jsonl_file.write_text('{"id": 1, "k": "a"}\n{"id": 2, "k": "b"}\n', encoding="utf-8")
            rows_jsonl, hdrs_jsonl = load_rows(jsonl_file)
            self.assertEqual(hdrs_jsonl, ["id", "k"])
            self.assertEqual(len(rows_jsonl), 2)


if __name__ == "__main__":
    unittest.main()
