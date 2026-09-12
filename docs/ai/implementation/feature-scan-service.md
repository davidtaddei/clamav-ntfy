---
phase: implementation
title: Permanent Scan Service — Implementation
description: Implementation notes for the long-running scan service.
---

# Implementation: Permanent Scan Service

## Development Setup

- Prerequisites: Python 3.13+, `pip install -r requirements.txt`, `clamav-ntfy-runner.sh` on PATH or via `RUNNER_PATH`, `curl`/`clamscan` as for the runner.
- pre-commit: `pip install pre-commit && pre-commit install`; `pre-commit run --all-files`.
- Local smoke (no ClamAV): run service with a mock runner script that echoes args and exits 0.

## Code Structure

```text
clamav-ntfy-runner.sh      # existing one-shot worker
clamav_ntfy_service.py     # FastAPI service (scheduler + HTTP)
requirements.txt           # fastapi, uvicorn, pydantic
docker/Dockerfile          # ENTRYPOINT → service; install python3 + deps + curl
tests/                     # unit tests for path guard + API
```

## Implementation Notes

### Core Features

- **Periodic scan:** Background thread sleeps `SCAN_INTERVAL`; enqueues job for `SCAN_PATH`.
- **Webhook `POST /scan`:** Pydantic `ScanRequest`; validate under `SCAN_ROOT`; enqueue.
- **Serialization:** `queue.Queue` + single worker thread calling the runner via `subprocess`.
- **Health / status:** `GET /health`, `GET /status` (no auth).

### Patterns

- Pass ntfy-related environment through to the runner child unchanged.
- Webhook jobs always add `--no-run-freshclam`.
- Use `Path.resolve()` and prefix check with `relative_to(scan_root)` for jail.
- FastAPI `HTTPException` mapped to `{"error": "..."}` for path failures.

## Quality Gates & CI/CD

- pre-commit (shellcheck, Python ast/debug hooks, whitespace).
- Docker image build must succeed with service as ENTRYPOINT.
- Class-based unittest suites via FastAPI `TestClient` for path validation and HTTP handlers.

## Error Handling

- Config errors at startup → log to stderr, exit 1.
- Runner non-zero (should be rare; runner exits 0 after jobs) → log and continue.
- Invalid webhook → 4xx JSON `{"error":"..."}` (or FastAPI 422 for schema validation).

## Security Notes

- No API authentication.
- Path containment under `SCAN_ROOT`.
- Never log ntfy tokens.
