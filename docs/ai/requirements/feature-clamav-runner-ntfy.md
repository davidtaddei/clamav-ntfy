---
phase: requirements
title: ClamAV Runner with ntfy.sh Notifications
description: A configurable runner that executes ClamAV, parses output, and sends alerts via ntfy.sh; supports systemd and Docker.
---

# Requirements: ClamAV Runner with ntfy.sh Notifications

## Problem Statement
**What problem are we solving?**

- Automated ClamAV scans (e.g. scheduled via systemd or run in Docker) often run unattended; operators need to know when a run completes and when threats are found.
- There is no single, configurable way to run ClamAV and get push notifications (e.g. to a phone or dashboard) for both “scan finished” and “infections detected” without coupling to a specific notification channel.
- Users want one runner that works in both systemd and Docker environments, with behaviour controlled by configuration (e.g. alert on completion and/or on findings, independently).

**Who is affected?** Operators and admins who schedule ClamAV (systemd timers, Docker jobs) and want ntfy.sh-based alerts.

**Current situation:** Ad-hoc scripts or manual checks; no standard, configurable runner that parses ClamAV output and notifies via ntfy.sh with separate toggles for completion vs findings.

## Goals & Objectives
**What do we want to achieve?**

- **Primary:** Provide a **POSIX shell** ClamAV runner script that:
  - Optionally runs `freshclam` before scanning (configurable: run or skip).
  - Invokes `clamscan` (assumed on PATH) with configurable arguments.
  - Parses ClamAV stdout/stderr and exit codes to detect completion and presence of findings (infected files).
  - Sends notifications via ntfy.sh, with **independent** configuration for:
    - **Alert on completion** — notify when the scan run finishes (optionally including summary: OK vs infected vs error).
    - **Alert on findings** — notify when one or more infected files are detected; **one notification per run with a summary** (e.g. “3 infected files”), not per file.
  - Forwards ClamAV stdout/stderr unchanged to the script’s stdout/stderr so systemd journal and Docker logs capture the full scan output.
  - **Always exits 0**; infection and error status are communicated via ntfy.sh, not process exit code.
- **Primary:** Require the user to supply ntfy.sh **topic** (required) and optionally **token** via environment variables or command-line arguments (no hardcoded secrets). Token is optional for secret-topic-only setups.
- **Primary:** Support a **configurable ntfy base URL**, defaulting to the public server (`https://ntfy.sh`), for self-hosted instances.
- **Primary:** Be usable as the main process in both **systemd** (e.g. service/timer) and **Docker** (e.g. ENTRYPOINT/CMD), with clear documentation and examples.
- **Primary:** Be usable as an **Unraid application** installable from the Unraid Community Applications marketplace, with clear mapping of environment variables and volumes in the template so Unraid users can configure topics, tokens, and scan paths from the UI.

- **Secondary:** Runner should be easy to configure (env vars and/or CLI flags), and behave predictably so Docker logs and journal capture full ClamAV output.

- **Non-goals (explicitly out of scope):**
  - Supporting notification backends other than ntfy.sh in this requirement (future work).
  - Implementing the ClamAV engine or virus definitions; the runner invokes the system/container’s ClamAV.
  - Guaranteeing delivery or retries for ntfy.sh (best-effort notifications).

## User Stories & Use Cases

- **As an operator,** I want to run ClamAV on a schedule (systemd timer) and receive an ntfy.sh notification when the scan completes, so that I know the job ran without having to check logs.
- **As an operator,** I want to receive an ntfy.sh notification only when ClamAV finds infected files, so that I am alerted on threats without noise when scans are clean.
- **As an operator,** I want to enable “alert on completion” and “alert on findings” independently (e.g. completion only, findings only, or both), so that I can tune noise vs visibility.
- **As an operator,** I want to supply the ntfy.sh topic and token via environment variables (e.g. in a systemd unit or Docker env), so that I can avoid putting secrets in scripts or CLI history.
- **As an operator,** I want to supply the ntfy.sh topic and token via command-line arguments, so that I can run the script ad hoc or from wrappers that pass args.
- **As an operator,** I want to receive an alert on ntfy.sh if the clamscan process exits in a non-zero fashion stating the scan is incomplete.
- **As a deployer,** I want to run this runner as a systemd service so that it integrates with the system’s scheduling and logging.
- **As a deployer,** I want to run this runner as the main process in a Docker container so that I can use it in containerized workflows without installing it on the host.
- **As an Unraid user,** I want to deploy this runner as an Unraid application from the Community Applications marketplace, so that I can configure ntfy settings and scan paths via the Unraid UI without hand-writing Docker commands.

**Edge cases to consider:**
- Findings notification: always a single summary per run (e.g. “N infected, M scanned”) to avoid noise and rate limits.
- Missing or invalid ntfy topic/token: fail fast with a clear error rather than running the scan and silently not notifying.

## Success Criteria
**How will we know when we're done?**

- A **POSIX shell** runner script exists that:
  - Accepts ntfy.sh **topic** (required) and **token** (optional) via env vars and/or CLI args (e.g. `NTFY_TOPIC`, `NTFY_TOKEN`, `--ntfy-topic`, `--ntfy-token`).
  - Accepts **ntfy base URL** (configurable, default `https://ntfy.sh`).
  - Accepts configuration to **enable/disable** “alert on completion” and “alert on findings” independently (e.g. env or CLI flags).
  - Accepts configuration to **run or skip `freshclam`** before scanning.
  - Invokes `clamscan` (on PATH) with configurable targets/options (e.g. pass-through args or a documented default).
  - Parses ClamAV output and exit codes to determine: run completed, and whether any infected files were found.
  - Sends notifications to ntfy.sh only when the corresponding option is enabled and when the relevant condition is met (completion and/or findings); findings are reported as **one summary notification per run**.
  - Forwards ClamAV stdout/stderr to the script’s stdout/stderr.
  - **Always exits 0** (no exit-code signalling to systemd/Docker for infections or errors).
- Documentation or examples show:
  - How to run the script under systemd (unit file or snippet).
  - How to run the script as the main process in Docker (Dockerfile or compose snippet).
- An Unraid Community Applications–compatible template (or documented example) exists that:
  - Uses the published Docker image for this runner.
  - Exposes configuration for `NTFY_TOPIC`, `NTFY_TOKEN`, `NTFY_BASE_URL`, and alert toggles as Unraid template variables.
  - Defines volume mappings for scan paths and ClamAV data in a way that works with typical Unraid storage layouts.
- No secrets are hardcoded; topic (required) and token (optional) are supplied by the user via env or CLI.

## Constraints & Assumptions
**What limitations do we need to work within?**

- **Technical:** Runner must work in typical systemd and Docker environments (shared: env vars, stdout/stderr). ClamAV `clamscan` is assumed to be on PATH in the execution environment.
- **Technical:** ntfy.sh API is used for publishing (e.g. POST to topic URL with optional auth). Base URL is configurable (default `https://ntfy.sh`) for self-hosted instances.
- **Assumptions:** Users have a valid ntfy topic and (if required) token; they are responsible for keeping these secret. We assume ClamAV exit codes: 0 = no virus, 1 = virus(es) found, 2 = error.

## Decisions (Resolved)

| Topic | Decision |
|-------|----------|
| **ClamAV command** | Configurable: optionally run `freshclam` before `clamscan`. Assume `clamscan` is on PATH. |
| **Alert on findings** | One notification per run with a summary (e.g. “N infected files”), not per infected file. |
| **Script language** | POSIX sh (no Bash 4+). |
| **Exit code** | Always exit 0; rely on ntfy.sh for infection/error alerts (no exit-code signalling to systemd/Docker). |
| **ntfy base URL** | Configurable (env or CLI); default `https://ntfy.sh`. |
| **Logging** | Forward ClamAV stdout/stderr unchanged to the script’s stdout/stderr for systemd journal and Docker logs. |
| **Token** | Optional; when unset, no Authorization header (secret-topic-only ntfy). |
| **Defaults** | run_freshclam on, alert_on_findings on, alert_on_completion off. |
| **Scan target** | Required; fail fast with usage if user supplies no path. |
| **freshclam failure** | Send warning notification, then proceed with clamscan. |
| **Shell** | POSIX sh (no Bash 4+). |
