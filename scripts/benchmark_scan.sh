#!/usr/bin/env bash
# Compare per-file shell scanning with a single-process Python scandir walk.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
FILE_COUNT="${FILE_COUNT:-1300}"
TMPDIR_BENCH="$(mktemp -d "${TMPDIR:-/tmp}/agent-os-bench.XXXXXX")"

cleanup() {
  rm -rf "${TMPDIR_BENCH}"
}
trap cleanup EXIT

TREE="${TMPDIR_BENCH}/markdown-tree"
mkdir -p "${TREE}"

python3 - "${TREE}" "${FILE_COUNT}" <<'PY'
import os
import sys

root = sys.argv[1]
count = int(sys.argv[2])
for index in range(count):
    bucket = os.path.join(root, f"bucket-{index // 50:03d}")
    os.makedirs(bucket, exist_ok=True)
    path = os.path.join(bucket, f"note-{index:04d}.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# Note {index}\n\nSynthetic markdown fixture {index}.\n")
PY

now_ns() {
  python3 - <<'PY'
import time
print(time.perf_counter_ns())
PY
}

shell_start="$(now_ns)"
# Per-file subprocess scanning: find launches stat and head for every markdown file.
find "${TREE}" -type f -name '*.md' -exec stat -c '%s %Y' {} \; -exec head -n 1 {} \; >/dev/null
shell_end="$(now_ns)"

python_start="$(now_ns)"
python3 "${REPO_ROOT}/scripts/fast_markdown_scan.py" "${TREE}" --quiet >/dev/null
python_end="$(now_ns)"

python3 - "${FILE_COUNT}" "${shell_start}" "${shell_end}" "${python_start}" "${python_end}" <<'PY'
import sys

count = int(sys.argv[1])
shell_ns = int(sys.argv[3]) - int(sys.argv[2])
python_ns = int(sys.argv[5]) - int(sys.argv[4])
shell_s = shell_ns / 1_000_000_000
python_s = python_ns / 1_000_000_000
speedup = (shell_s / python_s) if python_s > 0 else float("inf")
print(f"Synthetic markdown files: {count}")
print(f"Shell find/stat/head:     {shell_s:.4f}s")
print(f"Python os.scandir:        {python_s:.4f}s")
print(f"Speedup ratio:            {speedup:.2f}x")
if speedup < 1.0:
    raise SystemExit("benchmark did not show a speedup")
PY
