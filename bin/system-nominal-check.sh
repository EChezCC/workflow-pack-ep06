#!/usr/bin/env bash
# Read-only 7-pillar health check for a local agent workspace.
set -euo pipefail

DRY_RUN=0
JSON_OUT=0
WORKSPACE=""
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

usage() {
  cat <<'EOF'
Usage: system-nominal-check.sh [--dry-run] [--json] [--workspace DIR]

Read-only 7-pillar health check:
  1. Background jobs / daemons
  2. HTTP health endpoints
  3. Disk free space
  4. Dirty git repos
  5. RULES.md byte bloat and oversized doc hubs
  6. Stale open markdown tasks
  7. Expiry and quota cliffs
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --json)
      JSON_OUT=1
      shift
      ;;
    --workspace)
      if [[ $# -lt 2 ]]; then
        echo "error: --workspace requires a directory" >&2
        exit 2
      fi
      WORKSPACE="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "${WORKSPACE}" ]]; then
  if [[ -d "${REPO_ROOT}/sample-workspace" ]]; then
    WORKSPACE="${REPO_ROOT}/sample-workspace"
  else
    WORKSPACE="$(pwd)"
  fi
fi

if [[ ! -d "${WORKSPACE}" ]]; then
  echo "error: workspace not found: ${WORKSPACE}" >&2
  exit 2
fi

WORKSPACE="$(cd "${WORKSPACE}" && pwd)"
CONFIG_FILE="${WORKSPACE}/nominal-check.json"

cfg_get() {
  local key="$1"
  local default="${2:-}"
  python3 - "${CONFIG_FILE}" "${key}" "${default}" <<'PY'
import json, os, sys
path, key, default = sys.argv[1], sys.argv[2], sys.argv[3]
if not os.path.isfile(path):
    print(default)
    raise SystemExit(0)
with open(path, encoding="utf-8") as fh:
    data = json.load(fh)
value = data.get(key, default)
if isinstance(value, list):
    print("\n".join(str(item) for item in value))
else:
    print(value)
PY
}

resolve_path() {
  local maybe="$1"
  if [[ "${maybe}" = /* ]]; then
    printf '%s\n' "${maybe}"
  else
    printf '%s\n' "${WORKSPACE}/${maybe}"
  fi
}

FINDINGS_FILE="$(mktemp)"
trap 'rm -f "${FINDINGS_FILE}"' EXIT

record() {
  local pillar="$1"
  local status="$2"
  local message="$3"
  printf '%s\t%s\t%s\n' "${pillar}" "${status}" "${message}" >> "${FINDINGS_FILE}"
}

# --- Pillar 1: background jobs ---
JOB_STATUS_FILE="$(resolve_path "$(cfg_get job_status_file job-status.json)")"
if [[ -f "${JOB_STATUS_FILE}" ]]; then
  job_report="$(python3 - "${JOB_STATUS_FILE}" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    data = json.load(fh)
jobs = data.get("jobs", [])
bad = []
for job in jobs:
    name = str(job.get("name", "unnamed"))
    last_exit = int(job.get("last_exit", 0))
    if last_exit != 0:
        bad.append(f"{name} exit={last_exit}")
print(f"{len(jobs)}|{len(bad)}|{'; '.join(bad)}")
PY
)"
  IFS='|' read -r job_count job_bad job_detail <<< "${job_report}"
  if [[ "${job_bad}" -gt 0 ]]; then
    record 1 critical "job failures: ${job_detail}"
  else
    record 1 ok "all ${job_count} sample jobs report exit 0"
  fi
else
  record 1 warn "job status file missing: ${JOB_STATUS_FILE}"
fi

# --- Pillar 2: HTTP health endpoints ---
# Bash 3.2-compatible line reader (mapfile is Bash 4+).
ENDPOINTS=()
endpoint_line=""
while IFS= read -r endpoint_line || [[ -n "${endpoint_line}" ]]; do
  ENDPOINTS+=("${endpoint_line}")
done < <(cfg_get health_endpoints "https://example.com/health")
if [[ ${#ENDPOINTS[@]} -eq 0 || -z "${ENDPOINTS[0]:-}" ]]; then
  ENDPOINTS=("https://example.com/health")
fi

endpoint_failures=0
endpoint_notes=()
for endpoint in "${ENDPOINTS[@]}"; do
  [[ -z "${endpoint}" ]] && continue
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    if [[ "${endpoint}" =~ ^https?:// ]]; then
      endpoint_notes+=("simulated ${endpoint}")
    else
      endpoint_failures=$((endpoint_failures + 1))
      endpoint_notes+=("invalid URL ${endpoint}")
    fi
    continue
  fi
  http_code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 5 --connect-timeout 3 "${endpoint}" || true)"
  if [[ "${http_code}" =~ ^[23][0-9][0-9]$ ]]; then
    endpoint_notes+=("${endpoint} -> ${http_code}")
  else
    endpoint_failures=$((endpoint_failures + 1))
    endpoint_notes+=("${endpoint} -> ${http_code:-timeout}")
  fi
done

joined_endpoints="$(IFS='; '; echo "${endpoint_notes[*]}")"
if [[ "${endpoint_failures}" -gt 0 ]]; then
  record 2 critical "health endpoint failures: ${joined_endpoints}"
elif [[ "${DRY_RUN}" -eq 1 ]]; then
  record 2 ok "dry-run validated ${#ENDPOINTS[@]} endpoint(s): ${joined_endpoints}"
else
  record 2 ok "health endpoints reachable: ${joined_endpoints}"
fi

# --- Pillar 3: disk free space ---
DISK_PATH="$(resolve_path "$(cfg_get disk_path .)")"
DISK_WARN="$(cfg_get disk_warn_percent 85)"
DISK_CRIT="$(cfg_get disk_critical_percent 95)"
if [[ ! -e "${DISK_PATH}" ]]; then
  DISK_PATH="${WORKSPACE}"
fi
disk_used="$(df -P "${DISK_PATH}" | awk 'NR==2 {gsub(/%/, "", $5); print $5}')"
if [[ -z "${disk_used}" ]]; then
  record 3 warn "could not read disk usage for ${DISK_PATH}"
elif [[ "${disk_used}" -ge "${DISK_CRIT}" ]]; then
  record 3 critical "disk ${disk_used}% used on ${DISK_PATH} (critical >= ${DISK_CRIT}%)"
elif [[ "${disk_used}" -ge "${DISK_WARN}" ]]; then
  record 3 warn "disk ${disk_used}% used on ${DISK_PATH} (warn >= ${DISK_WARN}%)"
else
  record 3 ok "disk ${disk_used}% used on ${DISK_PATH}"
fi

# --- Pillar 4: dirty git repos ---
GIT_REPOS=()
git_repo_line=""
while IFS= read -r git_repo_line || [[ -n "${git_repo_line}" ]]; do
  GIT_REPOS+=("${git_repo_line}")
done < <(cfg_get git_repos ".")
if [[ ${#GIT_REPOS[@]} -eq 0 || -z "${GIT_REPOS[0]:-}" ]]; then
  GIT_REPOS=(".")
fi
dirty_repos=()
checked_repos=0
for repo in "${GIT_REPOS[@]}"; do
  [[ -z "${repo}" ]] && continue
  repo_path="$(resolve_path "${repo}")"
  if git -C "${repo_path}" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    checked_repos=$((checked_repos + 1))
    if [[ -n "$(git -C "${repo_path}" status --porcelain)" ]]; then
      dirty_repos+=("${repo_path}")
    fi
  elif git -C "${REPO_ROOT}" rev-parse --is-inside-work-tree >/dev/null 2>&1 && [[ "${repo}" == "." ]]; then
    checked_repos=$((checked_repos + 1))
    if [[ -n "$(git -C "${REPO_ROOT}" status --porcelain)" ]]; then
      dirty_repos+=("${REPO_ROOT}")
    fi
  fi
done
if [[ "${checked_repos}" -eq 0 ]]; then
  record 4 ok "no git work tree found for configured repos"
elif [[ ${#dirty_repos[@]} -gt 0 ]]; then
  record 4 warn "dirty git repos: ${dirty_repos[*]}"
else
  record 4 ok "checked ${checked_repos} git repo(s); working tree clean"
fi

# --- Pillar 5: RULES.md bloat and oversized docs ---
RULES_FILE="$(resolve_path "$(cfg_get rules_file RULES.md)")"
RULES_MAX="$(cfg_get rules_max_bytes 12800)"
DOCS_MAX="$(cfg_get docs_max_bytes 102400)"
rules_status="ok"
rules_message=""
if [[ -f "${RULES_FILE}" ]]; then
  rules_bytes="$(wc -c < "${RULES_FILE}" | tr -d ' ')"
  if [[ "${rules_bytes}" -gt "${RULES_MAX}" ]]; then
    rules_status="critical"
    rules_message="RULES.md is ${rules_bytes} B (limit ${RULES_MAX} B)"
  else
    rules_message="RULES.md is ${rules_bytes} B (limit ${RULES_MAX} B)"
  fi
else
  rules_status="warn"
  rules_message="RULES.md not found at ${RULES_FILE}"
fi

oversized_docs="$(python3 - "${WORKSPACE}" "${DOCS_MAX}" <<'PY'
import os, sys
root = sys.argv[1]
limit = int(sys.argv[2])
hits = []
for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__"}]
    for name in filenames:
        if not name.lower().endswith((".md", ".markdown")):
            continue
        path = os.path.join(dirpath, name)
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        if size > limit:
            hits.append(f"{os.path.relpath(path, root)} ({size} B)")
print("|".join(hits))
PY
)"
if [[ -n "${oversized_docs}" ]]; then
  if [[ "${rules_status}" != "critical" ]]; then
    rules_status="warn"
  fi
  rules_message="${rules_message}; oversized doc hubs: ${oversized_docs}"
else
  rules_message="${rules_message}; no markdown doc hubs exceed ${DOCS_MAX} B"
fi
record 5 "${rules_status}" "${rules_message}"

# --- Pillar 6: stale open markdown tasks ---
TASKS_DIR="$(resolve_path "$(cfg_get tasks_dir tasks)")"
STALE_DAYS="$(cfg_get stale_task_days 7)"
if [[ -d "${TASKS_DIR}" ]]; then
  stale_report="$(python3 - "${TASKS_DIR}" "${STALE_DAYS}" <<'PY'
import datetime as dt
import os
import re
import sys

tasks_dir = sys.argv[1]
stale_days = int(sys.argv[2])
today = dt.date.today()
status_re = re.compile(r"^status:\s*(\S+)", re.I | re.M)
date_re = re.compile(r"^(?:updated|date|created):\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", re.I | re.M)
stale = []
open_count = 0
for name in sorted(os.listdir(tasks_dir)):
    if not name.endswith(".md"):
        continue
    path = os.path.join(tasks_dir, name)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    status_match = status_re.search(text)
    if not status_match or status_match.group(1).lower() != "open":
        continue
    open_count += 1
    date_match = date_re.search(text)
    if not date_match:
        stale.append(f"{name} (open, missing date)")
        continue
    updated = dt.date.fromisoformat(date_match.group(1))
    age = (today - updated).days
    if age > stale_days:
        stale.append(f"{name} ({age}d)")
print(f"{open_count}|{len(stale)}|{'; '.join(stale)}")
PY
)"
  IFS='|' read -r open_tasks stale_count stale_detail <<< "${stale_report}"
  if [[ "${stale_count}" -gt 0 ]]; then
    record 6 warn "stale open tasks (>${STALE_DAYS}d): ${stale_detail}"
  else
    record 6 ok "no stale open tasks among ${open_tasks} open note(s)"
  fi
else
  record 6 warn "tasks directory missing: ${TASKS_DIR}"
fi

# --- Pillar 7: expiry and quota cliffs ---
EXPIRY_FILE="$(resolve_path "$(cfg_get expiries_file expiries-and-quotas.json)")"
EXPIRY_WARN="$(cfg_get expiry_warn_days 30)"
EXPIRY_CRIT="$(cfg_get expiry_critical_days 7)"
QUOTA_WARN="$(cfg_get quota_warn_percent 75)"
QUOTA_CRIT="$(cfg_get quota_critical_percent 90)"
if [[ -f "${EXPIRY_FILE}" ]]; then
  expiry_report="$(python3 - "${EXPIRY_FILE}" "${EXPIRY_WARN}" "${EXPIRY_CRIT}" "${QUOTA_WARN}" "${QUOTA_CRIT}" <<'PY'
import datetime as dt
import json
import sys

path = sys.argv[1]
warn_days = int(sys.argv[2])
crit_days = int(sys.argv[3])
quota_warn = float(sys.argv[4])
quota_crit = float(sys.argv[5])
today = dt.date.today()
with open(path, encoding="utf-8") as fh:
    data = json.load(fh)

crit = []
warn = []
ok_notes = []

for item in data.get("expiries", []):
    name = str(item.get("name", "unnamed"))
    expires_on = dt.date.fromisoformat(str(item["expires_on"]))
    remaining = (expires_on - today).days
    label = f"{name} expires in {remaining}d"
    if remaining <= crit_days:
        crit.append(label)
    elif remaining <= warn_days:
        warn.append(label)
    else:
        ok_notes.append(label)

for item in data.get("quotas", []):
    name = str(item.get("name", "unnamed"))
    if "used_pct" in item:
        pct = float(item["used_pct"])
    else:
        used = float(item.get("used", 0))
        limit = float(item.get("limit", 0) or 0)
        pct = (used / limit * 100) if limit else 0
    unit = str(item.get("unit", "")).strip()
    suffix = f" {unit}" if unit else ""
    label = f"{name} at {pct:.0f}%{suffix}"
    if pct >= quota_crit:
        crit.append(label)
    elif pct >= quota_warn:
        warn.append(label)
    else:
        ok_notes.append(label)

print(f"{len(crit)}|{len(warn)}|{'; '.join(crit)}|{'; '.join(warn)}|{'; '.join(ok_notes)}")
PY
)"
  IFS='|' read -r expiry_crit expiry_warn expiry_crit_detail expiry_warn_detail expiry_ok_detail <<< "${expiry_report}"
  if [[ "${expiry_crit}" -gt 0 ]]; then
    record 7 critical "expiry/quota cliffs: ${expiry_crit_detail}"
  elif [[ "${expiry_warn}" -gt 0 ]]; then
    record 7 warn "expiry/quota watch: ${expiry_warn_detail}"
  else
    record 7 ok "expiries and quotas within limits (${expiry_ok_detail})"
  fi
else
  record 7 warn "expiries file missing: ${EXPIRY_FILE}"
fi

python3 - "${FINDINGS_FILE}" "${JSON_OUT}" "${DRY_RUN}" "${WORKSPACE}" <<'PY'
import json
import sys

findings_path, json_out, dry_run, workspace = sys.argv[1:5]
rows = []
with open(findings_path, encoding="utf-8") as fh:
    for line in fh:
        line = line.rstrip("\n")
        if not line:
            continue
        pillar, status, message = line.split("\t", 2)
        rows.append({"pillar": int(pillar), "status": status, "message": message})

worst = "ok"
rank = {"ok": 0, "warn": 1, "critical": 2, "skip": 0}
for row in rows:
    if rank.get(row["status"], 0) > rank.get(worst, 0):
        worst = row["status"]

payload = {
    "workspace": workspace,
    "dry_run": dry_run == "1",
    "overall": worst,
    "pillars": rows,
}

if json_out == "1":
    print(json.dumps(payload, indent=2))
else:
    print("Self-Learning AI Agent OS — nominal check")
    print(f"Workspace: {workspace}")
    if dry_run == "1":
        print("Mode: dry-run (read-only, simulated endpoints)")
    print("")
    titles = {
        1: "Background jobs",
        2: "HTTP health endpoints",
        3: "Disk free space",
        4: "Dirty git repos",
        5: "Rule-file and doc-hub size",
        6: "Stale open tasks",
        7: "Expiry and quota cliffs",
    }
    for row in rows:
        title = titles.get(row["pillar"], f"Pillar {row['pillar']}")
        print(f"[{row['status'].upper():8}] P{row['pillar']} {title}: {row['message']}")
    print("")
    print(f"Overall: {worst}")
PY

if [[ "${DRY_RUN}" -eq 1 ]]; then
  exit 0
fi

if grep -q $'\tcritical\t' "${FINDINGS_FILE}"; then
  exit 1
fi
exit 0
