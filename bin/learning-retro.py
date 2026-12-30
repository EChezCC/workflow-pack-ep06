#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Weekly learning retrospective for a local agent workspace."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RULES_MAX_BYTES = 12800
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
HOME_PATH_RE = re.compile(
    r"(?:/" + "Users" + r"/|/" + "Volumes" + r"/|/" + "home" + r"/[A-Za-z0-9._-]+)"
)
API_KEY_RE = re.compile(
    r"(?:"
    + r"(?:sk|rk)-[A-Za-z0-9]{16,}"
    + r"|gh[pousr]_[A-Za-z0-9]{20,}"
    + r"|xox[baprs]-[A-Za-z0-9-]{10,}"
    + r"|AKIA[0-9A-Z]{16}"
    + r"|AIza[0-9A-Za-z_-]{20,}"
    + r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    + r")"
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def default_workspace() -> Path:
    repo_root = Path(__file__).resolve().parent.parent
    sample = repo_root / "sample-workspace"
    if sample.is_dir():
        return sample
    return Path.cwd()


def detect_pii(text: str) -> list[str]:
    hits: list[str] = []
    if EMAIL_RE.search(text):
        hits.append("email")
    if HOME_PATH_RE.search(text):
        hits.append("home-or-volume-path")
    if API_KEY_RE.search(text):
        hits.append("api-key-or-token")
    return hits


def load_events(log_path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if not log_path.is_file():
        return events
    with log_path.open(encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"invalid JSONL at {log_path}:{line_no}: {exc}") from exc
            if not isinstance(event, dict):
                raise SystemExit(f"invalid event object at {log_path}:{line_no}")
            events.append(event)
    return events


def event_blob(event: dict[str, Any]) -> str:
    return json.dumps(event, ensure_ascii=True, sort_keys=True)


def validate_event_for_write(event: dict[str, Any]) -> None:
    blob = event_blob(event)
    pii_hits = detect_pii(blob)
    if pii_hits:
        raise SystemExit("refusing to write event: PII patterns detected: " + ", ".join(pii_hits))
    if event.get("pii_scrubbed") is not True:
        raise SystemExit("refusing to write event: pii_scrubbed must be true")


def cluster_open_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        if str(event.get("status", "open")).lower() != "open":
            continue
        lane = str(event.get("lane", "")).strip() or "unknown"
        pattern = str(event.get("pattern", "")).strip() or "unknown"
        groups[(lane, pattern)].append(event)

    promotions: list[dict[str, Any]] = []
    for (lane, pattern), items in sorted(groups.items()):
        count = len(items)
        severities = {str(item.get("severity", "")).upper() for item in items}
        store_rejection = "P0" in severities and "store-rejection" in pattern.lower()
        if count >= 2 or (count >= 1 and store_rejection):
            reason = "rule-of-2" if count >= 2 else "p0-store-rejection"
            promotions.append(
                {
                    "lane": lane,
                    "pattern": pattern,
                    "count": count,
                    "reason": reason,
                    "promote_to": ["ci-check", "test", "eval", "skill"],
                }
            )
    return promotions


def rules_guard(workspace: Path) -> dict[str, Any]:
    rules_path = workspace / "RULES.md"
    if not rules_path.is_file():
        return {"present": False, "bytes": 0, "ok": False, "limit": RULES_MAX_BYTES}
    size = rules_path.stat().st_size
    return {
        "present": True,
        "bytes": size,
        "ok": size <= RULES_MAX_BYTES,
        "limit": RULES_MAX_BYTES,
    }


def pulse_summary(events: list[dict[str, Any]]) -> str:
    pulses = [
        event
        for event in events
        if str(event.get("stream", "")).lower() == "feedback"
        or str(event.get("pattern", "")).lower() == "csat-pulse"
        or "pulse" in event
    ]
    if not pulses:
        return "No customer-feedback pulse entries were logged this period."
    scores = [event.get("score") for event in pulses if isinstance(event.get("score"), (int, float))]
    latest = pulses[-1]
    summary = str(latest.get("summary", "Feedback received."))
    if scores:
        avg = sum(float(score) for score in scores) / len(scores)
        return f"{len(pulses)} pulse entr{'y' if len(pulses) == 1 else 'ies'}; average score {avg:.1f}/5. Latest: {summary}"
    return f"{len(pulses)} pulse entr{'y' if len(pulses) == 1 else 'ies'}. Latest: {summary}"


def build_digest(
    events: list[dict[str, Any]],
    promotions: list[dict[str, Any]],
    rules: dict[str, Any],
    unscrubbed: list[str],
) -> str:
    open_events = [event for event in events if str(event.get("status", "open")).lower() == "open"]
    closed_events = [event for event in events if str(event.get("status", "")).lower() == "closed"]
    attention: list[str] = []
    if promotions:
        for item in promotions:
            attention.append(
                f"Promote ({item['lane']}, {item['pattern']}) after {item['count']} hit(s) [{item['reason']}]."
            )
    if not rules["ok"]:
        if rules["present"]:
            attention.append(
                f"RULES.md is {rules['bytes']} B and exceeds the {rules['limit']} B guard."
            )
        else:
            attention.append("RULES.md is missing from the workspace.")
    if unscrubbed:
        attention.append("Unscrubbed events present: " + ", ".join(unscrubbed))

    if promotions or not rules["ok"] or unscrubbed:
        bottom = (
            "The learning loop found repeatable misses that should become automated checks, "
            "and the workspace still needs a short operator review."
        )
    else:
        bottom = "The learning loop is quiet: no Rule-of-2 promotions and the rules file is within budget."

    handled = []
    if closed_events:
        handled.append(f"{len(closed_events)} lesson(s) already closed.")
    handled.append("PII scrubbing is enforced before any new event is written.")
    handled.append(
        f"RULES.md byte guard is {'holding' if rules['ok'] else 'breached'} "
        f"({rules['bytes']} / {rules['limit']} B)."
    )

    lines = [
        "Bottom Line",
        bottom,
        "",
        "The Numbers",
        f"- Events logged: {len(events)}",
        f"- Open events: {len(open_events)}",
        f"- Closed events: {len(closed_events)}",
        f"- Rule-of-2 promotions: {len(promotions)}",
        f"- RULES.md size: {rules['bytes']} B",
        "",
        "Customer Satisfaction Pulse",
        pulse_summary(events),
        "",
        "Handled Behind the Scenes",
        *[f"- {item}" for item in handled],
        "",
        "Needs Your Attention",
    ]
    if attention:
        lines.extend(f"- {item}" for item in attention)
    else:
        lines.append("- Nothing requires operator action this week.")
    return "\n".join(lines) + "\n"


def append_event(log_path: Path, event: dict[str, Any], dry_run: bool) -> None:
    validate_event_for_write(event)
    if dry_run:
        print("dry-run: event accepted and not written")
        print(json.dumps(event, indent=2, sort_keys=True))
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=True) + "\n")
    print(f"logged event {event['id']} to {log_path}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Learning retrospective and event logger")
    parser.add_argument("--workspace", default=None, help="Workspace directory")
    parser.add_argument("--dry-run", action="store_true", help="Do not write the learning log")
    parser.add_argument("--log-event", action="store_true", help="Append a learning-log event")
    parser.add_argument("--stream", default="ops")
    parser.add_argument("--lane", default="")
    parser.add_argument("--severity", default="P2")
    parser.add_argument("--pattern", default="")
    parser.add_argument("--summary", default="")
    parser.add_argument("--check-ref", default="")
    parser.add_argument("--json", action="store_true", help="Print machine-readable digest data")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    workspace = Path(args.workspace).expanduser().resolve() if args.workspace else default_workspace()
    if not workspace.is_dir():
        print(f"error: workspace not found: {workspace}", file=sys.stderr)
        return 2

    log_path = workspace / "learning-log.jsonl"

    if args.log_event:
        missing = [name for name in ("lane", "pattern", "summary") if not getattr(args, name)]
        if missing:
            print("error: --log-event requires --lane, --pattern, and --summary", file=sys.stderr)
            return 2
        event = {
            "id": f"evt-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
            "ts": utc_now(),
            "stream": args.stream,
            "lane": args.lane,
            "severity": args.severity,
            "pattern": args.pattern,
            "summary": args.summary,
            "pii_scrubbed": True,
            "status": "open",
        }
        if args.check_ref:
            event["check_ref"] = args.check_ref
        append_event(log_path, event, args.dry_run)
        return 0

    events = load_events(log_path)
    unscrubbed = [
        str(event.get("id", "unknown"))
        for event in events
        if event.get("pii_scrubbed") is not True or detect_pii(event_blob(event))
    ]
    promotions = cluster_open_events(events)
    rules = rules_guard(workspace)
    digest = build_digest(events, promotions, rules, unscrubbed)

    if args.json:
        print(
            json.dumps(
                {
                    "workspace": str(workspace),
                    "events": len(events),
                    "promotions": promotions,
                    "rules": rules,
                    "unscrubbed": unscrubbed,
                    "digest": digest,
                },
                indent=2,
            )
        )
    else:
        print(digest, end="")

    if args.dry_run:
        return 0
    if unscrubbed or not rules["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
