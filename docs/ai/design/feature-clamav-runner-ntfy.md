---
phase: design
title: ClamAV Runner with ntfy.sh — System Design
description: Architecture, components, and interfaces for the runner script.
---

# Design: ClamAV Runner with ntfy.sh Notifications

## Architecture Overview

The system is a single shell script that orchestrates ClamAV and ntfy.sh. There are no separate services or daemons; the script runs as the main process (systemd unit or Docker entrypoint) and executes a linear pipeline.

```mermaid
flowchart LR
    subgraph Inputs
        ENV[Env vars]
        CLI[CLI args]
    end

    subgraph Runner["clamav-ntfy runner (POSIX)"]
        direction TB
        Config[Config resolution]
        Freshclam[Optional: freshclam]
        Clamscan[clamscan]
        Parser[Output parser]
        Notify[ntfy notifier]
        Config --> Freshclam
        Freshclam --> Clamscan
        Clamscan --> Parser
        Parser --> Notify
    end

    subgraph External
        ClamAV[(ClamAV / PATH)]
        ntfy[ntfy server]
    end

    ENV --> Config
    CLI --> Config
    Config --> Freshclam
    Freshclam --> ClamAV
    Clamscan --> ClamAV
    Clamscan --> Parser
    Notify --> ntfy
```

**Flow (sequential):**

1. **Config resolution** — Merge env vars and CLI args into a single config; validate required (topic only; token optional) and fail fast if missing. Require at least one scan target (path) in pass-through args; fail fast with usage if missing.
2. **Optional freshclam** — If enabled, run `freshclam`; forward its stdout/stderr. If freshclam exits non-zero: send a **warning notification** (e.g. “ClamAV: freshclam failed, proceeding with existing DB”), then proceed with clamscan.
3. **clamscan** — Run `clamscan` with user-supplied pass-through args (target path required); capture exit code and stream stdout/stderr to the script’s stdout/stderr (tee or direct forward).
4. **Output parser** — From clamscan’s exit code and (optionally) the "SCAN SUMMARY" block, derive: completed (yes/no), infected count, scanned count, and whether an error occurred (exit 2).
5. **ntfy notifier** — If “alert on completion” is on: send one completion notification (summary: OK / infected / error). If “alert on findings” is on and infected count &gt; 0: send one summary findings notification. Use configurable base URL and topic/token.

**Technology:** POSIX shell (sh); no Bash 4+ features. HTTP to ntfy via `curl` (assumed available in systemd/Docker images). ClamAV (`clamscan`, optionally `freshclam`) on PATH.

---

## Data Models

### Configuration (in-memory, no persistence)

| Name           | Source        | Required | Default       | Description |
|----------------|---------------|----------|---------------|-------------|
| `NTFY_TOPIC`   | env or CLI    | Yes      | —             | ntfy topic (e.g. `my-secret-topic`). |
| `NTFY_TOKEN`   | env or CLI    | No       | —             | ntfy auth token; when set, send as Bearer. When unset, no Authorization header (secret-topic-only). |
| `NTFY_BASE_URL`| env or CLI    | No       | `https://ntfy.sh` | Base URL for ntfy server. |
| `ALERT_ON_COMPLETION` | env or CLI | No  | `false`       | Send a notification when the run finishes. |
| `ALERT_ON_FINDINGS`   | env or CLI | No  | `true`        | Send a notification when infected files are found. |
| `RUN_FRESHCLAM`      | env or CLI | No  | `true`        | Run `freshclam` before `clamscan`. |
| Pass-through args     | CLI only  | Yes (target) | —       | Arguments passed to `clamscan`; must include at least one scan target (path). If missing, fail fast with usage. |

CLI overrides env when both set. Exact env names and CLI flags to be fixed in implementation (e.g. `--no-alert-on-completion`, `--alert-on-findings`, `--run-freshclam`).

### Scan result (derived during run)

| Field           | Source                | Use |
|-----------------|------------------------|-----|
| `exit_code`     | clamscan exit code     | 0 = OK, 1 = infected, 2 = error. |
| `infected_count`| Parsed from summary or exit 1 | For findings notification text. |
| `scanned_count` | Parsed from summary (optional) | For summary line “N infected, M scanned”. |
| `summary_text`  | Last “SCAN SUMMARY” block or synthetic | Optional for notification body. |

Parsing: ClamAV’s summary includes lines like `Infected files: N` and `Scanned files: M`. Parser reads from captured/streamed output; if parsing fails, fall back to exit code only (e.g. “infected” if exit 1, “error” if exit 2).

### Notification payload (outgoing to ntfy)

- **Completion:** Title e.g. “ClamAV scan complete”; body: status (OK / N infected / Scan failed) and optional one-line summary.
- **Findings:** Title e.g. “ClamAV: infected files found”; body: “N infected, M scanned” (and optionally hostname or scan path for context).

No persistent storage; all state is in-memory for the single run.

---

## API Design

### Runner CLI (external interface)

- **Invocation:** `./clamav-ntfy-runner.sh [options] [--] [clamscan pass-through args]`
- **Required:** Topic via env (`NTFY_TOPIC`) or CLI (`--ntfy-topic`). At least one scan target (path) in pass-through args; if missing, fail fast with usage.
- **Optional:** Token (env `NTFY_TOKEN` or CLI `--ntfy-token`); base URL; alert-on-completion (default off), alert-on-findings (default on), run-freshclam (default on).
- **Pass-through:** Everything after `--` is passed to `clamscan`; user must supply at least one target path (e.g. `-- /path/to/scan`). No default path; omit target → fail fast.
- **Output:** ClamAV stdout/stderr forwarded unchanged; script does not add extra logs except optionally to stderr (e.g. “Sending completion notification”).
- **Exit:** Always 0 (requirements).

### ntfy HTTP API (external dependency)

- **Publish:** `POST {NTFY_BASE_URL}/{topic}` with message body and optional headers (Title, Priority, Tags).
- **Auth:** When token is set, send as `Authorization: Bearer {token}`. When token is unset, omit the header (secret-topic-only setups).
- **Errors:** Best-effort; no retries. On HTTP failure, log to stderr and continue (script still exits 0).

### Internal interfaces (within the script)

- **Config:** Functions or inline to read env + parse CLI and produce a single config (POSIX: use variables only, no associative arrays).
- **Parser:** Function that takes raw clamscan output (and exit code) and returns infected_count, scanned_count, and status (ok|infected|error).
- **Notify:** Function that takes type (completion | findings), summary text, and config; builds POST and calls `curl`.

---

## Component Breakdown

| Component         | Responsibility |
|-------------------|----------------|
| **Config resolution** | Parse env and CLI; validate topic (required) and scan target in pass-through (required); token optional; defaults: base URL, run_freshclam=true, alert_on_findings=true, alert_on_completion=false. |
| **Freshclam step**    | If `RUN_FRESHCLAM` true, exec `freshclam`, forwarding stdout/stderr. On non-zero exit: send warning notification (“freshclam failed, proceeding with existing DB”), then proceed with clamscan. |
| **Clamscan step**     | Exec `clamscan` with pass-through args (target required); capture exit code; stream output to stdout/stderr (e.g. process substitution or tee so parser can also read). |
| **Output parser**     | Consume clamscan output (and exit code); extract “Infected files” / “Scanned files” from SCAN SUMMARY; return counts and status. |
| **ntfy notifier**    | Build POST body and headers; call `curl` to `{base_url}/{topic}`; optionally set Title/Priority (e.g. high for findings). |
| **Main flow**        | Orchestrate in order: config → optional freshclam → clamscan (+ forward + parse) → conditional notifications → exit 0. |

**Third-party:** ClamAV (clamscan, optional freshclam), curl, ntfy server. No database or frontend.

---

## Docker image (Dockerfile)

The runner is intended to run as the main process in a container; the design **provisions a Dockerfile that inherits from the official ClamAV images** and adds the runner script and any missing dependencies.

### Base image

- **Inherit from an official ClamAV image** (e.g. `clamav/clamav` or `clamav/clamav-debian` on Docker Hub, maintained by Cisco/ClamAV).
- Choose a specific tag (e.g. `latest` or a version tag) to ensure reproducible builds; avoid untagged `latest` in production if stability is required.
- Official images already provide `clamscan` and `freshclam` on PATH and appropriate user/permissions (e.g. non-root `clamav` user).

### Additions in the Dockerfile

- **curl:** Install if not present in the base image (e.g. Alpine: `apk add --no-cache curl`; Debian: `apt-get install -y --no-install-recommends curl`). Required for ntfy HTTP publish.
- **Runner script:** Copy `clamav-ntfy-runner.sh` into the image (e.g. `/usr/local/bin/clamav-ntfy-runner.sh`) and set execute permission.
- **ENTRYPOINT:** Set to the runner script path so the container’s main process is the runner.
- **CMD:** Provide a default that includes `--` and at least one scan target (e.g. `["--", "--recursive", "/scan"]`) so that `docker run image` works without extra args; users can override via `docker run image [options] -- <clamscan args>` or env.
- **Env:** Document or set default env (e.g. `NTFY_TOPIC=""`) so users must supply topic at runtime; no secrets in the image.
- **User:** Prefer running as the same non-root user as the base image (e.g. `clamav`) when installing curl and copying the script; do not switch to root in CMD.
- **Scan mount:** Document a conventional volume mount (e.g. `-v /host/path:/scan:ro`) so the default CMD has a valid in-container path to scan.

### Behaviour

- Single run per container start: the runner executes once (optional freshclam → clamscan → notifications) and exits 0; the container then stops. Suitable for cron-style or Kubernetes Job usage.
- Logs: ClamAV stdout/stderr are forwarded to the container’s stdout/stderr for `docker logs` and orchestration.

### Unraid application packaging

The same Docker image is intended to be used as an **Unraid application** via the Community Applications marketplace by providing an Unraid template that:

- References the published Docker image for this runner.
- Exposes **env vars** as template fields:
  - `NTFY_TOPIC` (required).
  - `NTFY_TOKEN` (optional).
  - `NTFY_BASE_URL` (optional, default `https://ntfy.sh`).
  - Boolean toggles (e.g. `ALERT_ON_COMPLETION`, `ALERT_ON_FINDINGS`, `RUN_FRESHCLAM`) mapped to Unraid’s on/off flags.
- Defines **volume mappings** for:
  - The path to scan (e.g. `/scan`) pointing to a user-selected Unraid share or path.
  - Optional ClamAV DB/cache directory if the base image exposes one and we want it persisted across runs.
- Documents **default command/arguments** (e.g. `-- --recursive /scan`) so a typical Unraid user can install from CA, set topic/token, pick a share to scan, and run without crafting manual Docker CLI invocations.

### Out of scope for design

- Multi-stage builds or custom ClamAV builds; use the official image as-is except for the additions above.
- Docker Compose or orchestration details; the design only provisions the Dockerfile and its contract (base image, ENTRYPOINT, CMD, env, and need for a scan path/volume).

---

## Design Decisions

| Decision | Choice | Rationale / alternatives |
|----------|--------|---------------------------|
| **Single script** | One script file | Matches “runner” requirement; easy to drop into systemd/Docker; no install beyond Shell + curl + ClamAV. |
| **Config: env + CLI** | Both supported, CLI overrides env | Env for systemd/Docker; CLI for ad hoc and scripting; override avoids env “sticking” when testing. |
| **Streaming ClamAV output** | Forward stdout/stderr in real time | Requirement: “forward logging”; journal and Docker logs see the same output as interactive run. |
| **Parsing summary** | Use “SCAN SUMMARY” block + exit code | Exit code alone is enough for “infected” vs “error”; summary gives counts for message text. If summary missing (e.g. killed), fall back to exit code. |
| **Token** | Optional | When set, send Bearer token; when unset, no Authorization header (supports secret-topic-only ntfy). |
| **freshclam failure** | Send warning notification, then proceed with clamscan | Operator is notified of DB update failure but scan still runs with existing DB. |
| **Default scan target** | None; fail fast | User must supply at least one path in pass-through args; if missing, print usage and exit (still 0 per requirement, or use 1 for usage error—implementation may choose). |
| **Defaults** | run_freshclam=true, alert_on_findings=true, alert_on_completion=false | Freshclam and findings alerts on by default; completion alert off to reduce noise. |
| **Portability** | POSIX sh | No Bash 4+; use variables only (no `declare -A`). Maximum portability for systemd/Docker. |
| **Docker base image** | Inherit from official ClamAV image | Use `clamav/clamav` or `clamav/clamav-debian`; add only curl (if missing) and the runner script; ENTRYPOINT = runner, CMD = default scan args. Single run per container. |
| **Unraid integration** | Use same Docker image with an Unraid CA template | No Unraid-specific build; treat Unraid as an orchestrator that supplies env/volumes/args via template, keeping image generic and reusable. |

---

## Non-Functional Requirements

- **Performance:** Runner overhead negligible; duration dominated by clamscan. Notifications are fire-and-forget (no blocking on ntfy response beyond one HTTP call).
- **Scalability:** Single-run script; no concurrency. Suitable for one scan per systemd timer or container run.
- **Security:** No secrets in script; topic/token from env or CLI. Token not logged. Base URL validated (e.g. allow only https or documented exceptions). Pass-through args passed as-is to clamscan (injection risk if args come from untrusted input; document that operator is responsible).
- **Reliability:** Best-effort notifications; no retries. Script always exits 0 so systemd/Docker do not restart on “infected” or “error”; operators rely on ntfy for alerts.
- **Portability:** POSIX sh only; no Bash 4+ features (no associative arrays). `curl` and `clamscan`/`freshclam` assumed on PATH.

---

## Decisions (Resolved)

| Topic | Decision |
|-------|----------|
| **freshclam failure** | Send a warning notification (“freshclam failed, proceeding with existing DB”), then proceed with clamscan. |
| **Default scan target** | Fail fast: require at least one path in pass-through args; if missing, print usage and exit. |
| **Alert / run defaults** | run_freshclam=true, alert_on_findings=true, alert_on_completion=false. |
| **Shell** | POSIX sh only; no Bash 4+ (no associative arrays). |
| **Token** | Optional; when unset, omit Authorization header (secret-topic-only). |
