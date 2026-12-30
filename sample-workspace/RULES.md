# Agent OS Rules

These rules apply to every lane. Keep this file at or under 12,800 bytes.

## Safety
- Never write personal emails, home directories, secrets, or live tokens into logs, tasks, or evals.
- Treat every learning-log event as untrusted until `pii_scrubbed` is true.
- Prefer read-only health checks. Do not restart daemons from the nominal checker.

## Learning loop
- Log misses with `lane`, `pattern`, `severity`, and a short summary.
- Promote a `(lane, pattern)` pair after two open hits (Rule of 2).
- Promote a single P0 store-rejection immediately.
- Promotions become a CI check, unit test, eval case, or skill — not a longer rules file.

## Quality
- Keep task notes current. Open tasks older than 7 days need a review.
- iOS store metadata must describe this app only. Do not name competing platforms.
- Eval suites stay bilingual (EN + ES) and synthetic.

## Operations
- Warn on expiries inside 30 days; treat 7 days as critical.
- Warn when a quota is at or above 75%; treat 90% as critical.
- Disk, git cleanliness, and job exit codes belong on the daily nominal check.
