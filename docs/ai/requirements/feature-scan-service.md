---
phase: requirements
title: Permanent Scan Service with Periodic Scans and Webhooks
description: Long-running service that periodically scans a configured path and exposes webhooks to trigger on-demand scans of files or directories.
---

# Requirements: Permanent Scan Service with Periodic Scans and Webhooks

## Problem Statement
**What problem are we solving?**

- The existing runner is a **one-shot** process: it scans once and exits. That fits systemd timers and Kubernetes Jobs, but not Unraid/Docker apps or hosts that expect a **always-on** container/service.
- Operators want automatic recurring scans of a configured path without an external cron/timer.
- Operators also want to trigger scans of individual files or directories (e.g. after a download finishes) via a simple HTTP webhook, without restarting the container or SSH’ing in.

**Who is affected?** Operators deploying clamav-ntfy as a long-lived Docker/Unraid/systemd service who need scheduled full-path scans plus on-demand targeted scans.

**Current situation:** One-shot `clamav-ntfy-runner.sh`; scheduling is external (systemd timer / orchestrator). No HTTP API.

## Goals & Objectives
**What do we want to achieve?**

- **Primary:** Provide a **permanently running service** that:
  - Periodically scans a **configured default path** on an interval.
  - Exposes **HTTP webhooks** to initiate scans of a **single file or directory**.
  - Reuses existing ntfy notification behaviour (completion / findings / freshclam warning) via the existing runner.
  - Remains suitable as the main process in Docker and as a systemd `Type=simple` service.
- **Primary:** Configurable scan interval, listen address/port, and default scan path.
- **Primary:** Restrict on-demand scan paths so callers cannot scan arbitrary filesystem locations outside an allowed root.
- **Primary:** Expose the scan API via **FastAPI** with **Pydantic** request/response models.
- **Secondary:** Keep the one-shot runner available for ad-hoc and Job-style use; the service invokes it for each scan job.
- **Secondary:** Health/status endpoint for orchestration and Unraid WebUI checks.
- **Secondary (added during implementation):** Web console (Nuxt) served by the service, plus job history, log tail, on-demand freshclam and optional quarantine (list/delete/restore) via the API.

- **Non-goals (explicitly out of scope):**
  - API authentication / authorization (no auth system; rely on network isolation or an external reverse proxy).
  - Parallel concurrent clamscan jobs (serialize scans).
  - Replacing ntfy with other notification backends.
  - Inotify/filesystem watchers (webhooks are the on-demand mechanism).

## User Stories & Use Cases

- **As an operator,** I want the container/service to stay running and scan `/scan` (or a configured path) on a schedule, so that I do not need an external cron or oneshot timer.
- **As an operator,** I want to `POST` a path to a webhook to scan one file or directory, so that automation (download clients, scripts) can request targeted scans.
- **As an operator,** I want on-demand paths limited to under the configured scan root, so that a compromised caller cannot scan or probe unrelated host paths.
- **As a deployer,** I want a health endpoint, so that Docker/Unraid/systemd can confirm the service is up.
- **As a deployer,** I want existing ntfy env/CLI behaviour preserved for each scan job, so that alerts stay consistent with the one-shot runner.

**Edge cases to consider:**

- Webhook arrives while a scan is already running → queue the request (or reject with clear status); do not run concurrent clamscans.
- Invalid / missing / out-of-root path → HTTP 4xx; do not start clamscan.
- Periodic and webhook scans share the same notification settings; webhook scans should skip `freshclam` by default (faster); periodic scans may run freshclam per existing config.
- Missing `NTFY_TOPIC` or default scan path at startup → fail fast and exit non-zero.

## Success Criteria
**How will we know when we're done?**

- A long-running service process exists that does not exit after a single scan.
- Configurable periodic scan of a default path (interval + path).
- HTTP webhook accepts a file or directory path and triggers a scan that produces the same class of ntfy notifications as the runner.
- Path allowlist under a configured root; no API auth.
- Scans are serialized (at most one clamscan at a time).
- Health endpoint returns success while the service is running.
- Documentation covers env/CLI, webhook examples, systemd long-running unit, and Docker port publish.
- One-shot runner remains usable independently.

## Constraints & Assumptions
**What limitations do we need to work within?**

- **Technical:** Reuse `clamav-ntfy-runner.sh` for scan + ntfy logic where practical.
- **Technical:** Service uses FastAPI + uvicorn + Pydantic (installed in the Docker image via `api/requirements.txt`).
- **Assumptions:** Default scan path is mounted/available (e.g. `/scan`); callers pass container-visible paths.
- **Assumptions:** ClamAV exit/notification semantics unchanged (runner still exits 0 after a job).
- **Assumptions:** API is reachable only on trusted/private networks, or operators terminate TLS/auth externally.

## Decisions (Resolved)

| Topic | Decision |
|-------|----------|
| **Process model** | Long-running service is the primary Docker/systemd entrypoint; one-shot runner retained as worker + ad-hoc tool. |
| **Concurrency** | Single active scan; additional requests queued FIFO. |
| **Webhook auth** | None; no API authentication. |
| **Path safety** | On-demand paths must resolve under `SCAN_ROOT` (default same as periodic path root). |
| **freshclam** | Periodic scans honour `RUN_FRESHCLAM`; webhook/on-demand scans default to `--no-run-freshclam`. |
| **Interval** | Integer seconds via `SCAN_INTERVAL` (default daily: `86400`). |
| **HTTP stack** | FastAPI + uvicorn with Pydantic models, wrapping the POSIX runner script. |
