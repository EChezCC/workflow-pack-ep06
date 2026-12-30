#!/usr/bin/env python3
"""Unit tests for the iOS metadata competing-platform linter."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_metadata_guard.py"


def load_module():
    spec = importlib.util.spec_from_file_location("check_metadata_guard", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError("unable to load check_metadata_guard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = load_module()


class MetadataGuardTests(unittest.TestCase):
    def test_positive_catch_android_and_google_play(self) -> None:
        text = "SampleApp is also listed on Android and Google Play."
        hits = set(guard.find_violations(text))
        self.assertIn("Android", hits)
        self.assertIn("Google Play", hits)

    def test_positive_catch_fire_tv_and_google_tv(self) -> None:
        text = "Streaming build for Fire TV and Google TV."
        hits = set(guard.find_violations(text))
        self.assertIn("Fire TV", hits)
        self.assertIn("Google TV", hits)

    def test_case_insensitivity(self) -> None:
        text = "available on ANDROID, google play, fire tv, and Google tv"
        hits = set(guard.find_violations(text))
        self.assertEqual(hits, {"Android", "Google Play", "Fire TV", "Google TV"})

    def test_clean_pass(self) -> None:
        fixture = ROOT / "sample-workspace" / "metadata" / "ios_listing.json"
        findings = guard.scan_path(fixture)
        self.assertEqual(findings, [])

    def test_clean_ios_copy_does_not_flag_iphone(self) -> None:
        text = "SampleApp helps you organize daily work on iPhone and iPad."
        self.assertEqual(guard.find_violations(text), [])

    def test_scan_json_reports_locator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dirty.json"
            path.write_text(
                json.dumps({"description": "Now on Google Play"}),
                encoding="utf-8",
            )
            findings = guard.scan_path(path)
            self.assertTrue(findings)
            self.assertTrue(any("Google Play" == item["term"] for item in findings))

    def test_self_test_cli(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--self-test"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("self-test passed", result.stdout)

    def test_cli_clean_fixture_exits_zero(self) -> None:
        fixture = ROOT / "sample-workspace" / "metadata" / "ios_listing.json"
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(fixture)],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_cli_dirty_fixture_exits_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dirty.json"
            path.write_text(json.dumps({"keywords": "android, notes"}), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(path)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("Android", result.stdout)


if __name__ == "__main__":
    unittest.main()
