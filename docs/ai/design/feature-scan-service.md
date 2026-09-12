---
phase: design
title: Permanent Scan Service — System Design
description: Architecture for long-running periodic scans and webhook-triggered path scans.
---

# Design: Permanent Scan Service with Periodic Scans and Webhooks

## Architecture Overview

The one-shot runner remains the scan/notify worker. A new **service** process is the long-lived main process: it schedules periodic jobs and serves a FastAPI HTTP API, each of which invokes the runner as a subprocess.

```mermaid
flowchart TB
    subgraph Inputs
        ENV[Env / CLI]
        Cron[Interval timer]
        WH[HTTP webhook clients]
    end

    subgraph Service["clamav_ntfy_service (FastAPI)"]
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
    Worker --> Runner
    Runner --> ClamAV
    Runner --> ntfy
```

**Flow:**

1. Service starts, validates config (`NTFY_TOPIC`, `SCAN_PATH` / `SCAN_ROOT`, interval, bind address).
2. Background scheduler enqueues a periodic scan of `SCAN_PATH` every `SCAN_INTERVAL` seconds (first run shortly after start).
3. FastAPI accepts webhook scan requests; validated paths are enqueued.
4. Worker thread dequeues one job at a time, runs `clamav-ntfy-runner.sh` with appropriate flags, streams child stdout/stderr to the service logs.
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
| `SCAN_INTERVAL` | env or CLI | No | `86400` | Seconds between periodic scans. |
| `SCAN_RECURSIVE` | env or CLI | No | `true` | Pass `--recursive` to clamscan for periodic (and webhook directory) scans. |
| `WEBHOOK_HOST` | env or CLI | No | `0.0.0.0` | Bind address. |
| `WEBHOOK_PORT` | env or CLI | No | `8080` | Listen port. |
| `RUN_FRESHCLAM` | env or CLI | No | `true` | Applied to **periodic** jobs only. |
| `RUNNER_PATH` | env or CLI | No | alongside service / `/usr/local/bin/clamav-ntfy-runner.sh` | Path to runner script. |

### Pydantic API models

- `ScanRequest`: `{ path: str }`
- `ScanQueuedResponse`: `{ status: "queued", id: str, path: str }`
- `HealthResponse`: `{ status: "ok" }`
- `StatusResponse` / `JobInfo`: queue and job snapshot fields
- `ErrorResponse`: `{ error: str }` for 4xx path errors

### Scan job (in-memory)

| Field | Description |
|-------|-------------|
| `id` | Opaque id (uuid4 hex). |
| `path` | Absolute resolved path to scan. |
| `source` | `periodic` \| `webhook`. |
| `run_freshclam` | bool (periodic: from config; webhook: false). |
| `queued_at` | timestamp. |

No persistent store.

---

## API Design

### HTTP (external)

| Method | Path | Body | Success | Errors |
|--------|------|------|---------|--------|
| `GET` | `/health` | — | `200` `HealthResponse` | — |
| `GET` | `/status` | — | `200` `StatusResponse` | — |
| `POST` | `/scan` | `ScanRequest` JSON | `202` `ScanQueuedResponse` | `400` / `403` / `404` with `ErrorResponse`; `422` validation |

No API authentication. Interactive OpenAPI at `/docs`.

**Path rules:**

1. Reject empty path (Pydantic + guard).
2. Resolve with `realpath` (must exist).
3. Require resolved path equals `SCAN_ROOT` or is under `SCAN_ROOT`.
4. Reject symlink escapes that resolve outside root.

### CLI (service)

```text
clamav_ntfy_service.py [options]
```

Mirrors env with flags such as `--scan-path`, `--scan-interval`, `--webhook-port`, `--scan-root`.

### Runner invocation (internal)

```text
clamav-ntfy-runner.sh [--no-run-freshclam] -- [--recursive] <path>
```

- Periodic: honour `RUN_FRESHCLAM`.
- Webhook: always `--no-run-freshclam`; pass `--recursive` when the target is a directory and `SCAN_RECURSIVE` is on.

---

## Component Breakdown

| Component | Responsibility |
|-----------|----------------|
| **Config** | Parse env/CLI; validate topic, paths, interval &gt; 0, port. |
| **FastAPI app** | Routes for health/status/scan; Pydantic models; uvicorn. |
| **Scheduler** | Sleep loop; enqueue periodic job. |
| **Queue + lock** | FIFO queue; single worker ensures one clamscan. |
| **Job executor** | `subprocess.run` runner; log output; update status. |
| **Path guard** | Resolve + root containment check. |
| **Runner script** | Existing scan + ntfy (unchanged contract). |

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

---

## Non-Functional Requirements

- **Performance:** Service idle overhead negligible; duration dominated by clamscan.
- **Reliability:** SIGTERM finishes current job when practical; queued jobs may be dropped on hard kill (document).
- **Security:** No API auth; path root jail; bind defaults to all interfaces (document firewall / Unraid network).
- **Observability:** Child runner output forwarded to service stdout/stderr; `/status` for queue/current job; OpenAPI `/docs`.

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
