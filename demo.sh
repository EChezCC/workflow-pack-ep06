#!/usr/bin/env bash
# One-command demo of the sample agent workspace.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${ROOT}"

echo "==> system-nominal-check.sh --dry-run --workspace ./sample-workspace"
./bin/system-nominal-check.sh --dry-run --workspace ./sample-workspace

echo
echo "==> learning-retro.py --dry-run --workspace ./sample-workspace"
python3 ./bin/learning-retro.py --dry-run --workspace ./sample-workspace

echo
echo "==> check_metadata_guard.py --self-test"
python3 ./scripts/check_metadata_guard.py --self-test

echo
echo "==> run_eval.py --validate-suite"
python3 ./eval-harness/run_eval.py --validate-suite

echo
echo "==> fast_markdown_scan.py quick check"
python3 ./scripts/fast_markdown_scan.py ./sample-workspace --quiet

echo
echo "demo.sh: clean pass"
