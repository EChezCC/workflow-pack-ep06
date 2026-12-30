#!/usr/bin/env python3
"""Single-process markdown mtime+size scanner using os.scandir."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any


def scan_markdown(root: Path) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    started = time.perf_counter()

    def walk(directory: str) -> None:
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    name = entry.name
                    if name in {".git", "__pycache__"}:
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            walk(entry.path)
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                    except OSError:
                        continue
                    if not name.lower().endswith((".md", ".markdown")):
                        continue
                    try:
                        stat = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    files.append(
                        {
                            "path": os.path.relpath(entry.path, root),
                            "size": stat.st_size,
                            "mtime": int(stat.st_mtime),
                        }
                    )
        except OSError:
            return

    walk(str(root))
    elapsed = time.perf_counter() - started
    total_bytes = sum(item["size"] for item in files)
    return {
        "root": str(root),
        "files": len(files),
        "bytes": total_bytes,
        "elapsed_seconds": elapsed,
        "entries": files,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fast markdown mtime+size scan")
    parser.add_argument("root", nargs="?", default=".", help="Directory to scan")
    parser.add_argument("--workspace", default=None, help="Alias for root directory")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--quiet", action="store_true", help="Print summary only")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = Path(args.workspace or args.root).expanduser().resolve()
    if not root.is_dir():
        print(f"error: directory not found: {root}", file=sys.stderr)
        return 2
    result = scan_markdown(root)
    if args.json:
        payload = dict(result)
        if args.quiet:
            payload.pop("entries", None)
        print(json.dumps(payload, indent=2))
        return 0
    print(
        f"scanned {result['files']} markdown file(s), "
        f"{result['bytes']} bytes, {result['elapsed_seconds']:.4f}s "
        f"under {result['root']}"
    )
    if not args.quiet:
        for item in result["entries"][:20]:
            print(f"- {item['path']} ({item['size']} B)")
        remaining = result["files"] - min(result["files"], 20)
        if remaining:
            print(f"... {remaining} more")
    return 0


if __name__ == "__main__":
    sys.exit(main())
