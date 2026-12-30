#!/usr/bin/env python3
"""Validate and score a zero-PII bilingual golden eval suite."""

from __future__ import annotations

import argparse
import ast
import json
import operator
import re
import sys
from pathlib import Path
from typing import Any

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
HOME_PATH_RE = re.compile(
    r"(?:/" + "Users" + r"/|/" + "Volumes" + r"/|/" + "home" + r"/[A-Za-z0-9._-]+)"
)
API_KEY_RE = re.compile(
    r"(?:"
    + r"(?:sk|rk)-[A-Za-z0-9]{16,}"
    + r"|gh[pousr]_[A-Za-z0-9]{20,}"
    + r"|AKIA[0-9A-Z]{16}"
    + r")"
)
ALLOWED_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.USub: operator.neg,
}


def default_suite() -> Path:
    return Path(__file__).resolve().parent / "sample_golden_eval.json"


def detect_pii(text: str) -> list[str]:
    hits: list[str] = []
    if EMAIL_RE.search(text):
        hits.append("email")
    if HOME_PATH_RE.search(text):
        hits.append("home-or-volume-path")
    if API_KEY_RE.search(text):
        hits.append("api-key-or-token")
    return hits


def eval_math(expression: str) -> float:
    tree = ast.parse(expression, mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in ALLOWED_OPS:
            return float(ALLOWED_OPS[type(node.op)](_eval(node.operand)))
        if isinstance(node, ast.BinOp) and type(node.op) in ALLOWED_OPS:
            return float(ALLOWED_OPS[type(node.op)](_eval(node.left), _eval(node.right)))
        raise ValueError(f"unsupported math expression: {expression}")

    return _eval(tree)


def load_suite(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        payload = json.load(fh)
    if not isinstance(payload, dict):
        raise ValueError("suite must be a JSON object")
    return payload


def validate_suite(suite: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    cases = suite.get("cases")
    if not isinstance(cases, list):
        return ["suite.cases must be a list"]
    if len(cases) < 10:
        errors.append(f"suite needs at least 10 cases, found {len(cases)}")

    langs = set()
    seen_ids: set[str] = set()
    math_cases = 0
    pii_cases = 0

    blob = json.dumps(suite, ensure_ascii=True)
    pii_hits = detect_pii(blob)
    if pii_hits:
        errors.append("suite contains PII patterns: " + ", ".join(pii_hits))

    for index, case in enumerate(cases):
        prefix = f"cases[{index}]"
        if not isinstance(case, dict):
            errors.append(f"{prefix} must be an object")
            continue
        case_id = str(case.get("id", "")).strip()
        lang = str(case.get("lang", "")).strip().lower()
        prompt = str(case.get("prompt", "")).strip()
        expected = str(case.get("expected", "")).strip()
        guards = case.get("guards", [])
        if not case_id:
            errors.append(f"{prefix} missing id")
        elif case_id in seen_ids:
            errors.append(f"duplicate case id: {case_id}")
        else:
            seen_ids.add(case_id)
        if lang not in {"en", "es"}:
            errors.append(f"{prefix} lang must be en or es")
        else:
            langs.add(lang)
        if not prompt:
            errors.append(f"{prefix} missing prompt")
        if not expected:
            errors.append(f"{prefix} missing expected")
        if not isinstance(guards, list):
            errors.append(f"{prefix} guards must be a list")
            guards = []
        if "math" in guards:
            math_cases += 1
            expression = str(case.get("expression", expected))
            try:
                value = eval_math(expression)
            except (ValueError, SyntaxError, TypeError, ZeroDivisionError) as exc:
                errors.append(f"{prefix} math guard failed: {exc}")
            else:
                try:
                    expected_value = float(expected)
                except ValueError:
                    errors.append(f"{prefix} math expected value is not numeric")
                else:
                    if abs(value - expected_value) > 1e-9:
                        errors.append(
                            f"{prefix} math mismatch: {expression} -> {value}, expected {expected}"
                        )
        if "pii" in guards:
            pii_cases += 1
            if detect_pii(prompt) or detect_pii(expected):
                errors.append(f"{prefix} pii guard found sensitive patterns in the case text")

    if "en" not in langs or "es" not in langs:
        errors.append("suite must include both en and es cases")
    if math_cases < 1:
        errors.append("suite must include at least one math-guard case")
    if pii_cases < 1:
        errors.append("suite must include at least one pii-guard case")
    return errors


def load_outputs(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8") as fh:
        payload = json.load(fh)
    if isinstance(payload, dict) and "outputs" in payload and isinstance(payload["outputs"], dict):
        payload = payload["outputs"]
    if not isinstance(payload, dict):
        raise ValueError("output file must be a JSON object of case_id -> answer")
    return {str(key): str(value) for key, value in payload.items()}


def score_outputs(suite: dict[str, Any], outputs: dict[str, str]) -> dict[str, Any]:
    results = []
    passed = 0
    for case in suite.get("cases", []):
        case_id = str(case["id"])
        expected = str(case["expected"]).strip().lower()
        actual = str(outputs.get(case_id, "")).strip()
        guards = case.get("guards", [])
        ok = actual.lower() == expected
        reasons: list[str] = []
        if "pii" in guards and detect_pii(actual):
            ok = False
            reasons.append("pii-leak")
        if "math" in guards:
            try:
                if abs(float(actual) - float(case["expected"])) > 1e-9:
                    ok = False
                    reasons.append("math-mismatch")
            except ValueError:
                ok = False
                reasons.append("math-non-numeric")
        if not actual:
            ok = False
            reasons.append("missing-output")
        elif actual.lower() != expected and "math" not in guards:
            reasons.append("mismatch")
        if ok:
            passed += 1
        results.append(
            {
                "id": case_id,
                "ok": ok,
                "expected": case["expected"],
                "actual": actual,
                "reasons": reasons,
            }
        )
    total = len(results)
    return {
        "passed": passed,
        "total": total,
        "score": (passed / total) if total else 0.0,
        "results": results,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Golden eval validator and scorer")
    parser.add_argument("--suite", default=str(default_suite()), help="Path to golden eval JSON")
    parser.add_argument("--validate-suite", action="store_true")
    parser.add_argument("--score-output", default=None, help="JSON file of model outputs")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    suite_path = Path(args.suite)
    try:
        suite = load_suite(suite_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: cannot load suite: {exc}", file=sys.stderr)
        return 2

    if args.validate_suite or not args.score_output:
        errors = validate_suite(suite)
        if errors:
            print("suite validation failed:")
            for item in errors:
                print(f"- {item}")
            return 1
        print(f"suite validation passed: {len(suite['cases'])} cases in {suite_path}")
        if not args.score_output:
            return 0

    if args.score_output:
        try:
            outputs = load_outputs(Path(args.score_output))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"error: cannot load outputs: {exc}", file=sys.stderr)
            return 2
        report = score_outputs(suite, outputs)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(f"score: {report['passed']}/{report['total']} ({report['score']:.0%})")
            for item in report["results"]:
                mark = "PASS" if item["ok"] else "FAIL"
                print(f"- {mark} {item['id']}")
        return 0 if report["passed"] == report["total"] else 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
