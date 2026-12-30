#!/usr/bin/env python3
"""Generic App Store Guideline 2.3.10 metadata linter for iOS listings."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable

FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Android", re.compile(r"\bandroid\b", re.I)),
    ("Google Play", re.compile(r"\bgoogle\s*play\b", re.I)),
    ("Fire TV", re.compile(r"\bfire\s*tv\b", re.I)),
    ("Google TV", re.compile(r"\bgoogle\s*tv\b", re.I)),
)

SCAN_SUFFIXES = {".json", ".strings", ".txt", ".plist"}


def iter_strings(value: Any, prefix: str = "$") -> Iterable[tuple[str, str]]:
    if isinstance(value, str):
        yield prefix, value
        return
    if isinstance(value, dict):
        for key, child in value.items():
            yield from iter_strings(child, f"{prefix}.{key}")
        return
    if isinstance(value, list):
        for index, child in enumerate(value):
            yield from iter_strings(child, f"{prefix}[{index}]")


def find_violations(text: str) -> list[str]:
    hits: list[str] = []
    for label, pattern in FORBIDDEN_PATTERNS:
        if pattern.search(text):
            hits.append(label)
    return hits


def scan_text(text: str, source: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for label in find_violations(text):
        findings.append({"source": source, "term": label, "detail": "competing platform mention"})
    return findings


def scan_json_file(path: Path) -> list[dict[str, str]]:
    raw = path.read_text(encoding="utf-8")
    findings: list[dict[str, str]] = []
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return scan_text(raw, str(path))
    for locator, text in iter_strings(payload):
        for label in find_violations(text):
            findings.append(
                {
                    "source": f"{path}:{locator}",
                    "term": label,
                    "detail": "competing platform mention",
                }
            )
    return findings


def scan_path(path: Path) -> list[dict[str, str]]:
    if path.is_file():
        if path.suffix.lower() == ".json":
            return scan_json_file(path)
        return scan_text(path.read_text(encoding="utf-8"), str(path))

    if not path.is_dir():
        raise FileNotFoundError(f"path not found: {path}")

    findings: list[dict[str, str]] = []
    for child in sorted(path.rglob("*")):
        if child.is_file() and child.suffix.lower() in SCAN_SUFFIXES:
            findings.extend(scan_path(child))
    return findings


def self_test() -> int:
    clean = {
        "name": "SampleApp",
        "description": "SampleApp helps you organize daily work on iPhone and iPad.",
    }
    dirty = {
        "name": "SampleApp",
        "description": "Also available on Android and Google Play.",
    }
    mixed_case = "Works with google tv and FIRE TV boxes."

    failures: list[str] = []
    if find_violations(json.dumps(clean)):
        failures.append("clean fixture unexpectedly flagged")
    dirty_hits = set(find_violations(json.dumps(dirty)))
    if "Android" not in dirty_hits or "Google Play" not in dirty_hits:
        failures.append("dirty fixture missed Android/Google Play")
    mixed_hits = set(find_violations(mixed_case))
    if "Google TV" not in mixed_hits or "Fire TV" not in mixed_hits:
        failures.append("case-insensitive Fire TV / Google TV catch failed")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        clean_path = root / "clean.json"
        dirty_path = root / "dirty.json"
        clean_path.write_text(json.dumps(clean), encoding="utf-8")
        dirty_path.write_text(json.dumps(dirty), encoding="utf-8")
        if scan_path(clean_path):
            failures.append("scan_path flagged clean JSON")
        if not scan_path(dirty_path):
            failures.append("scan_path missed dirty JSON")
        if not scan_path(root):
            failures.append("directory scan missed dirty JSON")

    if failures:
        print("self-test failed:")
        for item in failures:
            print(f"- {item}")
        return 1
    print("self-test passed: clean fixture ok; competing platform names detected")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="iOS metadata competing-platform linter")
    parser.add_argument("path", nargs="?", help="JSON/strings file or directory to scan")
    parser.add_argument("--self-test", action="store_true", help="Run built-in fixture checks")
    parser.add_argument("--json", action="store_true", help="Print findings as JSON")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.path:
        print("error: provide a file/directory or --self-test", file=sys.stderr)
        return 2
    target = Path(args.path)
    try:
        findings = scan_path(target)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"path": str(target), "findings": findings}, indent=2))
    elif findings:
        print(f"metadata guard failed: {len(findings)} finding(s)")
        for item in findings:
            print(f"- {item['source']}: {item['term']}")
    else:
        print(f"metadata guard passed: {target}")

    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
