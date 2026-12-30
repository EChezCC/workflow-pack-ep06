# Self-Learning AI Agent OS

MIT starter pack for a local, $0/mo agent workspace: read-only health checks, a Rule-of-2 learning loop, CI guards, and a reproducible markdown-scan benchmark.

All fixtures are synthetic. Paths, names, and endpoints use placeholders such as `./sample-workspace`, `SampleApp`, `Acme`, and `https://example.com`.

## Quickstart

```bash
git clone <this-repo>
cd workflow-pack-ep06
chmod +x bin/*.sh bin/*.py scripts/*.sh scripts/*.py demo.sh eval-harness/*.py
./demo.sh
```

Requirements: Bash, Python 3.12+, `curl`, and `shellcheck` for local linting. `bin/learning-retro.py` is stdlib-only and runs with `python3` or `uv run --script`.

## Demo

`./demo.sh` runs the sample workspace end to end and exits `0` on a clean pass:

1. `bin/system-nominal-check.sh --dry-run --workspace ./sample-workspace`
2. `bin/learning-retro.py --dry-run --workspace ./sample-workspace`
3. `scripts/check_metadata_guard.py --self-test`
4. `eval-harness/run_eval.py --validate-suite`
5. `scripts/fast_markdown_scan.py` quick check

The sample workspace is wired so the dry-run can show real findings: one stale open task, one token inside the 30-day expiry window, a Rule-of-2 `(ci, timeout-retry)` cluster, and a P0 store-rejection promotion.

## Architecture

| Piece | Role |
| --- | --- |
| `bin/system-nominal-check.sh` | 7-pillar read-only health check (`--dry-run`, `--json`, `--workspace`) |
| `bin/learning-retro.py` | PII-scrubbed event log, Rule-of-2 clustering, 12,800 B `RULES.md` guard, weekly digest |
| `scripts/check_metadata_guard.py` | iOS metadata linter for competing platform names |
| `scripts/fast_markdown_scan.py` | Single-process `os.scandir` mtime+size scan |
| `scripts/benchmark_scan.sh` | 1,300-file synthetic tree comparing shell `find`/`stat`/`head` vs Python |
| `eval-harness/run_eval.py` | Bilingual EN+ES golden suite with math and PII guards |

### Health pillars

1. Background jobs / daemons (`job-status.json`)
2. HTTP health endpoints (simulated in `--dry-run`)
3. Disk free space
4. Dirty git repos
5. `RULES.md` size (`<= 12800` B) and oversized markdown hubs (`> 100` KB)
6. Open markdown tasks older than 7 days
7. Expiry and quota cliffs (`expiries-and-quotas.json`)

### Learning loop

`--log-event` writes a JSONL lesson only when `pii_scrubbed` is true and the payload has no email, home-path, or API-key patterns. Open events cluster on `(lane, pattern)`. Two hits promote the pair to a CI check, test, eval, or skill. A single P0 store rejection promotes immediately.

The weekly digest prints five plain-English parts: Bottom Line, The Numbers, Customer Satisfaction Pulse, Handled Behind the Scenes, and Needs Your Attention.

## Directory map

```
.
├── bin/
│   ├── system-nominal-check.sh
│   └── learning-retro.py
├── scripts/
│   ├── check_metadata_guard.py
│   ├── fast_markdown_scan.py
│   └── benchmark_scan.sh
├── eval-harness/
│   ├── run_eval.py
│   ├── sample_golden_eval.json
│   └── sample_output.json
├── sample-workspace/
│   ├── RULES.md
│   ├── learning-log.jsonl
│   ├── expiries-and-quotas.json
│   ├── nominal-check.json
│   ├── job-status.json
│   ├── tasks/
│   └── metadata/ios_listing.json
├── tests/
├── demo.sh
├── LICENSE
└── README.md
```

## Useful commands

```bash
./bin/system-nominal-check.sh --json --workspace ./sample-workspace
python3 bin/learning-retro.py --workspace ./sample-workspace --log-event \
  --stream ops --lane ci --severity P2 --pattern timeout-retry \
  --summary "Sample timeout during fixture run." --dry-run
python3 scripts/check_metadata_guard.py sample-workspace/metadata
python3 eval-harness/run_eval.py --score-output eval-harness/sample_output.json
scripts/benchmark_scan.sh
python3 -m pytest -v
```

## License

MIT. See [LICENSE](LICENSE). Copyright (c) 2026 Eric Chez.
