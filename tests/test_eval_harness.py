#!/usr/bin/env python3
"""Unit tests for the golden eval harness."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "eval-harness" / "run_eval.py"
SUITE = ROOT / "eval-harness" / "sample_golden_eval.json"
OUTPUT = ROOT / "eval-harness" / "sample_output.json"


def load_module():
    spec = importlib.util.spec_from_file_location("run_eval", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError("unable to load run_eval.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


eval_mod = load_module()


class EvalHarnessTests(unittest.TestCase):
    def test_validate_sample_suite(self) -> None:
        suite = eval_mod.load_suite(SUITE)
        self.assertEqual(eval_mod.validate_suite(suite), [])
        langs = {case["lang"] for case in suite["cases"]}
        self.assertEqual(langs, {"en", "es"})
        self.assertGreaterEqual(len(suite["cases"]), 10)

    def test_score_sample_output(self) -> None:
        suite = eval_mod.load_suite(SUITE)
        outputs = eval_mod.load_outputs(OUTPUT)
        report = eval_mod.score_outputs(suite, outputs)
        self.assertEqual(report["passed"], report["total"])

    def test_cli_validate_suite(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--validate-suite"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_cli_score_output(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--score-output", str(OUTPUT)],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("12/12", result.stdout)


if __name__ == "__main__":
    unittest.main()
