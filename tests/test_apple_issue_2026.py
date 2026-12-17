"""Independent totals and CLI contract for the source-bound November notes."""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from credit_atlas.apple_issue_2026 import report


class AppleIssue2026(unittest.TestCase):
    def test_full_original_face_path(self):
        result = report("2026-11-09", "2036-11-09")
        self.assertEqual(result["original_face_usd"], 7_500_000_000)
        self.assertEqual(result["selected_window"], {
            "rows": 74, "scheduled_principal_usd": 7_500_000_000,
            "known_fixed_interest_subtotal_usd": "1996750000.00",
            "unknown_floating_coupon_rows": 20,
            "total_interest_usd": None, "total_cash_flow_usd": None,
        })
        self.assertEqual(result["calendar_years"]["2027"]["known_fixed_interest_subtotal_usd"],
                         "313750000.00")
        self.assertEqual(result["calendar_years"]["2028"]["scheduled_principal_usd"],
                         1_500_000_000)
        self.assertEqual(result["calendar_years"]["2029"]["scheduled_principal_usd"],
                         1_750_000_000)
        self.assertFalse(result["dscr_qualified"])
        self.assertIsNone(result["current_outstanding_usd"])
        self.assertTrue(all(r["adjusted_payment_date"] is None for r in result["cash_flow_rows"]))

    def test_source_and_cutoff(self):
        early = report("2026-11-02", "2036-11-09")
        self.assertIsNone(early["prior_yend_disclosure"])
        before = report("2026-11-08", "2036-11-09")
        self.assertEqual(before["status"], "NOT_YET_FILED")
        self.assertIsNone(before["source"])
        self.assertIsNone(before["selected_window"])
        self.assertEqual(before["prior_yend_disclosure"]["principal_usd"], 78_678_000_000)
        source = report("2026-11-09", "2036-11-09")["source"]
        self.assertEqual(source["earliest_event_date"], "2026-11-05")
        self.assertEqual(source["filing_and_close_date"], "2026-11-09")

    def test_rate_and_timing_are_not_filled(self):
        floating = report("2027-02-09", "2028-11-09", "2028-float")
        self.assertEqual(floating["terms"][0]["compounded_sofr_spread_bps"], 33)
        self.assertEqual(len(floating["cash_flow_rows"]), 7)
        first, last = floating["cash_flow_rows"][0], floating["cash_flow_rows"][-1]
        self.assertEqual(first["nominal_coupon_date"], "2027-05-09")
        self.assertEqual(first["payment_convention"], "modified_following")
        self.assertEqual(last["payment_convention"], "following")
        self.assertEqual(last["principal_usd"], 500_000_000)
        self.assertIsNone(last["interest_usd"])

    def test_cli_fixed_only_and_invalid_window(self):
        root = Path(__file__).resolve().parents[1]
        cmd = [sys.executable, "-B", "-m", "credit_atlas.apple_issue_2026"]
        env = {**os.environ, "PYTHONPATH": str(root / "src")}
        got = subprocess.run(
            cmd + ["--series", "2028-fixed", "--through", "2027-05-09"],
            cwd=root, env=env, check=True, capture_output=True, text=True,
        )
        only = json.loads(got.stdout)
        self.assertEqual(only["selected_window"]["total_cash_flow_usd"], "23250000.00")
        self.assertIsNone(only["cash_flow_rows"][0]["adjusted_payment_date"])
        bad = subprocess.run(
            cmd + ["--as-of", "2027-05-10", "--through", "2027-05-09"],
            cwd=root, env=env, capture_output=True, text=True,
        )
        self.assertEqual(bad.returncode, 2)
