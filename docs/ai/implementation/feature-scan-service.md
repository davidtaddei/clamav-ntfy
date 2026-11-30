---
phase: implementation
title: Permanent Scan Service — Implementation
description: Implementation notes for the long-running scan service and web console.
---

# Implementation: Permanent Scan Service

## Development Setup

- Prerequisites: Python 3.13+, `pip install -r api/requirements.txt`, `curl`/`clamscan` as for the runner.
- Run the service from the repo root: `NTFY_TOPIC=dev SCAN_PATH=/tmp python -m api`.
- Web console: Node 22+, `corepack enable` (Yarn version pinned via `packageManager` in `web/package.json`), then `cd web && yarn install && yarn dev`.
- pre-commit: `pip install pre-commit && pre-commit install`; `pre-commit run --all-files`.
- Local smoke (no ClamAV): point `RUNNER_PATH` at a mock runner script that echoes a clamscan summary and exits 0 (as the tests do).

## Code Structure

```text
api/
  __main__.py              # python -m api → main()
  main.py                  # resolve paths, start ScanService, run uvicorn
  config.py                # Config dataclass; env + argparse CLI
  app.py                   # create_app(): routes at / and /api, CORS, static UI mount
  models.py                # Pydantic request/response models
  service.py               # ScanService: queue, scheduler + worker threads, job history, logs, quarantine
  paths.py                 # resolve_under_root / resolve_destination_under_root (path jail)
  parsing.py               # parse_clamscan_output (counts, infected files, status)
  clamav-ntfy-runner.sh    # one-shot worker (scan + ntfy), invoked per scan job
  requirements.txt         # fastapi, uvicorn, pydantic, httpx (TestClient)
web/                       # Nuxt 4 SPA (Vue + TypeScript); dev server proxies /api to the service
docker/Dockerfile          # multi-stage: build web UI, then ClamAV + API + static UI; ENTRYPOINT python3 -m api
tests/test_scan_service.py # unittest classes: path guard, parsing, HTTP API, config, scheduler
```

## Implementation Notes

### Core Features

- **Periodic scan:** Scheduler thread enqueues a scan of `SCAN_PATH` a few seconds after start, then every `SCAN_INTERVAL` seconds; `SCAN_INTERVAL=0` disables it.
- **Webhook `POST /scan`:** Pydantic `ScanRequest`; validated under `SCAN_ROOT`; enqueued with `--no-run-freshclam`.
- **`POST /freshclam`:** Queues a standalone virus DB update job (runs `freshclam` directly, not via the runner).
- **Serialization:** `queue.Queue` + single worker thread; runner/freshclam run via `subprocess.Popen` with output streamed line by line to stdout and the in-memory log buffer.
- **Job history / logs:** Bounded deques (`JOB_HISTORY_SIZE`, last 500 log lines) exposed via `/jobs`, `/jobs/{id}`, `/logs`.
- **Quarantine:** When `QUARANTINE_PATH` is set, scans pass `--move=<path>` to clamscan; `/quarantine` lists, deletes and restores files (restore destination must be under `SCAN_ROOT` and must not exist).
- **Web UI:** When `WEB_DIST` points at a built Nuxt `.output/public`, the app serves it on `/` with an SPA fallback.
- **Routes:** Every API route is mounted both at `/api/…` (used by the UI) and at the root (curl / backward compatibility).

### Patterns

- Pass ntfy-related config through to the runner child via its environment.
- Use `Path.resolve()` and `relative_to(scan_root)` for the path jail; quarantine names must be bare file names.
- FastAPI `HTTPException` mapped to `{"error": "..."}`.

## Quality Gates & CI/CD

All jobs in `.github/workflows/ci.yml` must pass:

- **pre-commit:** shellcheck, Python ast/debug hooks, whitespace, etc.
- **Python tests:** `pip install -r api/requirements.txt`, then `python -m unittest discover -s tests -v`.
- **Web lint:** `corepack enable`, `yarn install --immutable`, `yarn format-check` (Prettier), `yarn lint-check` (ESLint) in `web/`.
- **Docker build:** image build (which also runs `yarn generate`) must succeed with the service as ENTRYPOINT.

## Error Handling

- Config errors at startup → message on stderr, exit 1.
- Job exceptions are caught in the worker, logged, and recorded as an `error` job; the service keeps running.
- Invalid webhook → 4xx JSON `{"error":"..."}` (or FastAPI 422 for schema validation).

## Security Notes

- No API authentication; quarantine delete/restore and scan triggers are open to anyone who can reach the port.
- `CORS_ORIGINS` defaults to `*`; set an explicit list when the UI is served from another origin.
- Path containment under `SCAN_ROOT`; quarantine file names cannot traverse.
- Never log ntfy tokens.
