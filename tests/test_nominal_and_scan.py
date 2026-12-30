#!/usr/bin/env python3
"""CLI tests for the nominal checker and markdown scanner."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOMINAL = ROOT / "bin" / "system-nominal-check.sh"
SCAN = ROOT / "scripts" / "fast_markdown_scan.py"
WORKSPACE = ROOT / "sample-workspace"


class NominalAndScanTests(unittest.TestCase):
    def test_nominal_dry_run_json(self) -> None:
        result = subprocess.run(
            [
                str(NOMINAL),
                "--dry-run",
                "--json",
                "--workspace",
                str(WORKSPACE),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(len(payload["pillars"]), 7)
        messages = " ".join(item["message"] for item in payload["pillars"])
        self.assertIn("stale open tasks", messages)

    def test_fast_markdown_scan_sample_workspace(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCAN), str(WORKSPACE), "--quiet"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("markdown file", result.stdout)


if __name__ == "__main__":
    unittest.main()
