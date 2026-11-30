---
phase: design
title: Permanent Scan Service — System Design
description: Architecture for long-running periodic scans and webhook-triggered path scans.
---

# Design: Permanent Scan Service with Periodic Scans and Webhooks

## Architecture Overview

The one-shot runner remains the scan/notify worker. A new **service** process (the `api` package, run as `python -m api`) is the long-lived main process: it schedules periodic jobs and serves a FastAPI HTTP API, each of which invokes the runner as a subprocess. It can also serve a static Nuxt web console from the same port.

```mermaid
flowchart TB
    subgraph Inputs
        ENV[Env / CLI]
        Cron[Interval timer]
        WH[HTTP webhook clients]
        UI[Web console]
    end

    subgraph Service["api package (FastAPI)"]
        Config[Config]
        Sched[Periodic scheduler]
        API[FastAPI + Pydantic]
        Queue[Scan queue / lock]
        Worker[Job runner]
        Config --> Sched
        Config --> API
        Sched --> Queue
        API --> Queue
        Queue --> Worker
    end

    subgraph WorkerExt["Per job"]
        Runner[clamav-ntfy-runner.sh]
        ClamAV[(clamscan / freshclam)]
        ntfy[ntfy server]
    end

    ENV --> Config
    Cron --> Sched
    WH --> API
    UI --> API
    Worker --> Runner
    Runner --> ClamAV
    Runner --> ntfy
```

**Flow:**

1. Service starts, validates config (`NTFY_TOPIC`, `SCAN_PATH` / `SCAN_ROOT`, interval, bind address).
2. Background scheduler enqueues a periodic scan of `SCAN_PATH` every `SCAN_INTERVAL` seconds (first run shortly after start; `0` disables).
3. FastAPI accepts webhook scan and freshclam requests; validated paths are enqueued.
4. Worker thread dequeues one job at a time, runs `clamav-ntfy-runner.sh` (scan jobs) or `freshclam` (DB update jobs), streams child output to stdout and an in-memory log buffer, and records the result in job history.
5. Process stays alive until SIGTERM/SIGINT (finish current job, then exit).

**Technology:** FastAPI + uvicorn + Pydantic; background threads for scheduler/worker. POSIX runner unchanged for scan + ntfy.

---

## Data Models

### Service configuration

| Name | Source | Required | Default | Description |
|------|--------|----------|---------|-------------|
| `NTFY_TOPIC` / token / base / alerts | Same as runner | Topic yes | Runner defaults | Passed through to runner env. |
| `SCAN_PATH` | env or CLI | Yes | `/scan` | Default path for periodic scans. |
| `SCAN_ROOT` | env or CLI | No | same as `SCAN_PATH` | Allowed root for webhook paths (resolved realpath must be under this root). |
| `SCAN_INTERVAL` | env or CLI | No | `86400` | Seconds between periodic scans; `0` disables periodic scans. |
| `SCAN_RECURSIVE` | env or CLI | No | `true` | Pass `--recursive` to clamscan for periodic (and webhook directory) scans. |
| `WEBHOOK_HOST` | env or CLI | No | `0.0.0.0` | Bind address. |
| `WEBHOOK_PORT` | env or CLI | No | `8080` | Listen port. |
| `RUN_FRESHCLAM` | env or CLI | No | `true` | Applied to **periodic** jobs only. |
| `RUNNER_PATH` | env or CLI | No | `api/clamav-ntfy-runner.sh` (alongside the package) | Path to runner script; falls back to the bundled copy if missing. |
| `QUARANTINE_PATH` | env or CLI | No | — (disabled) | If set, scans pass `--move=<path>` to clamscan and the quarantine API is enabled. |
| `WEB_DIST` | env or CLI | No | — (disabled) | Built Nuxt static directory served on `/`. |
| `CORS_ORIGINS` | env | No | `*` | Comma-separated allowed browser origins. |
| `JOB_HISTORY_SIZE` | env | No | `100` | Number of finished jobs kept in memory. |

### Pydantic API models (`api/models.py`)

- `ScanRequest`: `{ path: str }`
- `ScanQueuedResponse`: `{ status: "queued", id: str, path: str }`
- `FreshclamQueuedResponse`: `{ status: "queued", id: str }`
- `HealthResponse`: `{ status: "ok" }`
- `StatusResponse`: scanning flag, current/last job, queue length, next periodic time, scan/quarantine config
- `JobInfo` / `JobsResponse`: job snapshot (kind, source, timestamps, status, counts, `infected_files`, message)
- `LogsResponse` / `LogEntry`: tail of runner/freshclam output
- `QuarantineListResponse`, `RestoreRequest`, `RestoreResponse`, `DeleteResponse`
- `ErrorResponse`: `{ error: str }` for 4xx errors

### Scan job (in-memory)

| Field | Description |
|-------|-------------|
| `id` | Opaque id (uuid4 hex). |
| `path` | Absolute resolved path to scan (`None` for freshclam jobs). |
| `source` | `periodic` \| `webhook` \| `api`. |
| `kind` | `scan` \| `freshclam`. |
| `run_freshclam` | bool (periodic: from config; webhook: false). |
| `queued_at` / `started_at` | timestamps. |

No persistent store: job history and logs are bounded in-memory deques and are lost on restart.

---

## API Design

### HTTP (external)

| Method | Path | Body | Success | Errors |
|--------|------|------|---------|--------|
| `GET` | `/health` | — | `200` `HealthResponse` | — |
| `GET` | `/status` | — | `200` `StatusResponse` | — |
| `GET` | `/jobs` | — | `200` `JobsResponse` | — |
| `GET` | `/jobs/{id}` | — | `200` `JobInfo` | `404` |
| `GET` | `/logs?limit=N` | — | `200` `LogsResponse` (N capped at 500) | — |
| `POST` | `/scan` | `ScanRequest` JSON | `202` `ScanQueuedResponse` | `400` / `403` / `404` with `ErrorResponse`; `422` validation |
| `POST` | `/freshclam` | — | `202` `FreshclamQueuedResponse` | — |
| `GET` | `/quarantine` | — | `200` `QuarantineListResponse` | — |
| `DELETE` | `/quarantine/{name}` | — | `200` `DeleteResponse` | `400` / `404` |
| `POST` | `/quarantine/{name}/restore` | `RestoreRequest` JSON | `200` `RestoreResponse` | `400` / `403` / `404` |

Every route is served at `/api/<path>` (used by the web console) and at `/<path>` (backward compatible). No API authentication. Interactive OpenAPI at `/docs`.

**Path rules:**

1. Reject empty path (Pydantic + guard).
2. Resolve with `realpath` (must exist).
3. Require resolved path equals `SCAN_ROOT` or is under `SCAN_ROOT`.
4. Reject symlink escapes that resolve outside root.

### CLI (service)

```text
python -m api [options]
```

Mirrors env with flags such as `--scan-path`, `--scan-root`, `--scan-interval`, `--webhook-host`, `--webhook-port`, `--runner-path`, `--quarantine-path`, `--web-dist`, `--no-scan-recursive`, `--no-run-freshclam`.

### Runner invocation (internal)

```text
clamav-ntfy-runner.sh [--no-run-freshclam] -- [--recursive] [--move=<QUARANTINE_PATH>] <path>
```

- Periodic: honour `RUN_FRESHCLAM`.
- Webhook: always `--no-run-freshclam`.
- Both: pass `--recursive` when the target is a directory and `SCAN_RECURSIVE` is on; pass `--move` when quarantine is enabled.

---

## Component Breakdown

| Component | Responsibility |
|-----------|----------------|
| **Config** (`api/config.py`) | Parse env/CLI; validate topic, interval &ge; 0, runner path. |
| **FastAPI app** (`api/app.py`) | Routes under `/` and `/api`; CORS; error mapping; static UI mount. |
| **Scheduler** (`api/service.py`) | Sleep loop; enqueue periodic job. |
| **Queue + lock** (`api/service.py`) | FIFO queue; single worker ensures one clamscan/freshclam at a time. |
| **Job executor** (`api/service.py`) | `subprocess.Popen` runner/freshclam; stream output to stdout + log buffer; record job history. |
| **Quarantine** (`api/service.py`) | List/delete/restore files in `QUARANTINE_PATH`. |
| **Path guard** (`api/paths.py`) | Resolve + root containment check for scan targets and restore destinations. |
| **Output parser** (`api/parsing.py`) | Counts, infected file list and status from clamscan output. |
| **Runner script** (`api/clamav-ntfy-runner.sh`) | Existing scan + ntfy (unchanged contract; line-buffered output when `stdbuf` exists). |
| **Web console** (`web/`) | Nuxt SPA: status, queue scans, freshclam, results, logs, quarantine. |

---

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| **FastAPI + shell runner** | Split | Typed HTTP API with OpenAPI; keep proven POSIX notify/scan logic. |
| **No API auth** | None | No auth system in place; operators isolate the listen address/network. |
| **Serialize scans** | One at a time | ClamAV is CPU/IO heavy; avoids DB lock contention and noisy overlapping ntfy. |
| **Queue vs reject-when-busy** | FIFO queue | Automation can fire-and-forget; status exposes depth. |
| **Webhook skips freshclam** | Default | On-demand scans should be fast; DB updates on the periodic schedule. |
| **Scan root allowlist** | Required containment | Reduces “scan arbitrary paths” risk on exposed ports. |
| **Docker ENTRYPOINT** | Service | Matches Unraid/always-on expectation; one-shot still available by overriding entrypoint/cmd. |
| **First periodic scan** | Soon after start (short delay) | Useful feedback on deploy; interval applies between subsequent runs. |
| **Web console** | Static Nuxt build served by the API | One port and one container; no separate Node runtime in production. |
| **Quarantine** | Optional `clamscan --move` | Off by default; operators opt in with `QUARANTINE_PATH`. |

---

## Non-Functional Requirements

- **Performance:** Service idle overhead negligible; duration dominated by clamscan.
- **Reliability:** SIGTERM finishes current job when practical; queued jobs may be dropped on hard kill (document).
- **Security:** No API auth; path root jail; bind defaults to all interfaces (document firewall / Unraid network).
- **Security:** Quarantine delete/restore are unauthenticated; `CORS_ORIGINS` defaults to `*`.
- **Observability:** Child output forwarded to service stdout; `/status`, `/jobs`, `/logs`; OpenAPI `/docs`.

---

## Decisions (Resolved)

| Topic | Decision |
|-------|----------|
| **Entrypoint** | Docker/systemd default → service; override to runner for one-shot. |
| **Queue** | Unbounded FIFO in-memory (document memory risk under abuse; network isolation recommended). |
| **Recursive** | Default on for directories; files scanned without requiring recursive. |
| **Port** | `8080` default. |
| **Interval default** | `86400` seconds. |
| **HTTP stack** | FastAPI + uvicorn + Pydantic. |
| **Auth** | None. |
