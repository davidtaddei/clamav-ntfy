---
phase: implementation
title: ClamAV Runner with ntfy — Implementation
description: Implementation notes for the runner script.
---

# Implementation: ClamAV Runner with ntfy

## Delivered

- **`api/clamav-ntfy-runner.sh`** — POSIX sh script (moved under `api/` with the scan service, which invokes it per job); config via env and CLI; optional freshclam → clamscan → parse summary → ntfy notifications. Always exits 0 after a run; exit 1 for usage/validation errors.
- **`README.md`** — Quick start, configuration table, systemd and Docker examples.

## Code layout

- Single script; no modules. Functions: `_parse_bool`, `usage`, `_ntfy_send`. Pass-through args kept in `"$@"` and passed to `clamscan "$@"` to preserve quoting (paths with spaces).
- Temp dir via `mktemp -d` for log and exit-code file; `trap 'rm -rf "$TMPDIR_SCAN"' EXIT` for cleanup.
- Summary parsing: `grep -E 'Infected files: [0-9]+'` / `Scanned files: [0-9]+'`; fallback to exit code when parsing fails.

## Dependencies

- `curl`, `clamscan` (and `freshclam` if run_freshclam on). `mktemp -d`, `grep -E` (POSIX).

## Testing

- Run `./api/clamav-ntfy-runner.sh --help` and with missing topic/target to confirm validation and exit 1.
- Full run requires ClamAV and (optionally) a valid ntfy topic for live notifications.

## Quality gates & CI/CD

- pre-commit is used for development and runs in CI/CD (see Implementation Guide); shellcheck covers the runner.
- Docker image is built in CI/CD for branches and main from `docker/Dockerfile`; since the scan service, its ENTRYPOINT is the service rather than the runner (see [scan service design](../design/feature-scan-service.md)).
- All checks must pass before merging to main.
