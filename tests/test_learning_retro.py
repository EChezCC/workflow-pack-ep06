#!/usr/bin/env python3
"""Unit tests for the learning retrospective CLI."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bin" / "learning-retro.py"


def load_module():
    spec = importlib.util.spec_from_file_location("learning_retro", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError("unable to load learning-retro.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


retro = load_module()


class LearningRetroTests(unittest.TestCase):
    def test_sample_workspace_triggers_rule_of_two(self) -> None:
        events = retro.load_events(ROOT / "sample-workspace" / "learning-log.jsonl")
        self.assertGreaterEqual(len(events), 6)
        self.assertTrue(all(event.get("pii_scrubbed") is True for event in events))
        promotions = retro.cluster_open_events(events)
        pairs = {(item["lane"], item["pattern"]) for item in promotions}
        self.assertIn(("ci", "timeout-retry"), pairs)
        self.assertIn(("release", "store-rejection"), pairs)

    def test_pii_email_is_rejected(self) -> None:
        email = "agent" + "@" + "examplecorp.test"
        hits = retro.detect_pii(f"contact {email}")
        self.assertIn("email", hits)

    def test_pii_home_path_is_rejected(self) -> None:
        home = "/" + "Users" + "/sample/project"
        hits = retro.detect_pii(f"path {home}")
        self.assertIn("home-or-volume-path", hits)

    def test_log_event_dry_run_does_not_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "RULES.md").write_text("# rules\n", encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--workspace",
                    str(workspace),
                    "--dry-run",
                    "--log-event",
                    "--lane",
                    "ci",
                    "--pattern",
                    "timeout-retry",
                    "--summary",
                    "Sample timeout during fixture run.",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse((workspace / "learning-log.jsonl").exists())

    def test_log_event_rejects_email(self) -> None:
        email = "agent" + "@" + "examplecorp.test"
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--workspace",
                    str(workspace),
                    "--log-event",
                    "--lane",
                    "support",
                    "--pattern",
                    "contact-leak",
                    "--summary",
                    f"Do not store {email}",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((workspace / "learning-log.jsonl").exists())

    def test_digest_contains_five_parts(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--dry-run",
                "--workspace",
                str(ROOT / "sample-workspace"),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for heading in (
            "Bottom Line",
            "The Numbers",
            "Customer Satisfaction Pulse",
            "Handled Behind the Scenes",
            "Needs Your Attention",
        ):
            self.assertIn(heading, result.stdout)
        self.assertIn("timeout-retry", result.stdout)

    def test_rules_byte_guard(self) -> None:
        rules = retro.rules_guard(ROOT / "sample-workspace")
        self.assertTrue(rules["ok"])
        self.assertLessEqual(rules["bytes"], 12800)

    def test_json_digest(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--dry-run",
                "--json",
                "--workspace",
                str(ROOT / "sample-workspace"),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertGreaterEqual(len(payload["promotions"]), 1)


if __name__ == "__main__":
    unittest.main()
