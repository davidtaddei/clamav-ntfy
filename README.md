[![CI](https://github.com/davidtaddei/clamav-ntfy/actions/workflows/ci.yml/badge.svg)](https://github.com/davidtaddei/clamav-ntfy/actions/workflows/ci.yml)

# clamav-ntfy

Long-running ClamAV scan service with [ntfy.sh](https://ntfy.sh) notifications and a Nuxt web console. Periodically scans a configured path and exposes a FastAPI HTTP API for on-demand scans, results, quarantine, and virus DB updates. A one-shot runner script remains available for ad-hoc or Job-style use.

## Layout

| Path | Role |
|------|------|
| `api/` | FastAPI package (`python -m api`), runner script, Python deps |
| `web/` | Nuxt operations console (dev server or static build) |
| `docker/` | Multi-stage image: API + built UI on one port |

## Requirements

- **Service:** Python 3 with deps from `api/requirements.txt` (FastAPI, uvicorn, Pydantic), plus `curl`, `clamscan` (and optionally `freshclam`) on `PATH`
- **Web (dev):** Node 22+, Yarn 4 via `corepack enable` (pinned in `web/package.json`)
- **One-shot runner:** POSIX shell (`sh`), same ClamAV/`curl` deps
- **ntfy:** topic (required); token optional for secret-topic-only setups

## Quick start (service)

```sh
pip install -r api/requirements.txt

# Long-running: periodic scan + API (+ optional UI) on :8080
NTFY_TOPIC=your-secret-topic SCAN_PATH=/data \
  python -m api --scan-interval 3600 --webhook-port 8080

# With local Nuxt static build served from the same process
cd web && yarn install && yarn generate && cd ..
WEB_DIST=web/.output/public NTFY_TOPIC=your-secret-topic SCAN_PATH=/data \
  python -m api

# Trigger an on-demand scan
curl -sS -X POST http://127.0.0.1:8080/api/scan \
  -H 'Content-Type: application/json' \
  -d '{"path":"/data/downloads/file.bin"}'
```

OpenAPI docs: `http://127.0.0.1:8080/docs`
Web UI (when `WEB_DIST` is set): `http://127.0.0.1:8080/`

### Web console (Nuxt, local dev)

```sh
# Terminal 1 — API
NTFY_TOPIC=dev SCAN_PATH=/tmp python -m api

# Terminal 2 — UI (proxies /api → :8080)
cd web && yarn install && yarn dev
```

Opens on `:3000`. Use it to view status, queue scans, update the virus DB, browse results, and manage quarantine.

Enable quarantine (infected files are moved via clamscan `--move`):

```sh
QUARANTINE_PATH=/quarantine NTFY_TOPIC=your-secret-topic SCAN_PATH=/data \
  python -m api
```

Prefer a quarantine directory **outside** `SCAN_PATH`.

## Quick start (one-shot runner)

```sh
NTFY_TOPIC=your-secret-topic ./api/clamav-ntfy-runner.sh -- /path/to/scan

NTFY_TOPIC=your-topic ./api/clamav-ntfy-runner.sh --no-run-freshclam --alert-on-completion -- --recursive /data
```

## Configuration

### Shared (ntfy / alerts)

| Env var | CLI (runner) | Default | Description |
|--------|-----|--------|-------------|
| `NTFY_TOPIC` | `--ntfy-topic` | *(required)* | ntfy topic |
| `NTFY_TOKEN` | `--ntfy-token` | — | Optional; Bearer token. Omit for secret-topic-only. |
| `NTFY_BASE_URL` | `--ntfy-base-url` | `https://ntfy.sh` | Base URL (e.g. self-hosted) |
| `ALERT_ON_COMPLETION` | `--alert-on-completion` / `--no-alert-on-completion` | off | Notify when scan finishes |
| `ALERT_ON_FINDINGS` | `--alert-on-findings` / `--no-alert-on-findings` | on | Notify when infected files found |
| `RUN_FRESHCLAM` | `--run-freshclam` / `--no-run-freshclam` | on | Run freshclam before **periodic** scans |

### Service-only

| Env var | CLI | Default | Description |
|--------|-----|--------|-------------|
| `SCAN_PATH` | `--scan-path` | `/scan` | Path scanned on the periodic schedule |
| `SCAN_ROOT` | `--scan-root` | same as `SCAN_PATH` | Allowed root for webhook paths |
| `SCAN_INTERVAL` | `--scan-interval` | `86400` | Seconds between periodic scans; `0` disables automatic scans |
| `SCAN_RECURSIVE` | `--no-scan-recursive` | on | Pass `--recursive` for directory scans |
| `WEBHOOK_HOST` | `--webhook-host` | `0.0.0.0` | Bind address |
| `WEBHOOK_PORT` | `--webhook-port` | `8080` | Listen port |
| `RUNNER_PATH` | `--runner-path` | `api/clamav-ntfy-runner.sh` | Path to one-shot runner |
| `QUARANTINE_PATH` | `--quarantine-path` | — | If set, infected files are moved here (`clamscan --move`) |
| `WEB_DIST` | `--web-dist` | — | Built Nuxt static dir (serves UI on `/`) |
| `CORS_ORIGINS` | — | `*` | Comma-separated browser origins for the web UI |
| `JOB_HISTORY_SIZE` | — | `100` | In-memory scan/freshclam history size |

CLI overrides env. Boolean env: `1`/`true`/`yes`/`on` = on, `0`/`false`/`no`/`off` = off.

## HTTP API

FastAPI app with Pydantic request/response models (see `/docs` for the interactive schema). Routes are available at **`/api/…`** (preferred) and the same paths without the prefix (backward compatible).

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/health` | Liveness (`{"status":"ok"}`) |
| `GET` | `/api/status` | Queue / current / last job + quarantine flags |
| `GET` | `/api/jobs` | In-memory job history (includes running job) |
| `GET` | `/api/jobs/{id}` | Single job detail |
| `GET` | `/api/logs` | Last N scan/freshclam log lines (default/max 500) |
| `POST` | `/api/scan` | Queue scan of a file or directory |
| `POST` | `/api/freshclam` | Queue a virus DB update |
| `GET` | `/api/quarantine` | List quarantined files (empty if disabled) |
| `DELETE` | `/api/quarantine/{name}` | Permanently delete a quarantined file |
| `POST` | `/api/quarantine/{name}/restore` | Move file back under `SCAN_ROOT` |

`POST /api/scan` body (JSON): `{"path":"/scan/foo"}`. Response `202` with `{"status":"queued","id":"…","path":"…"}`.

`POST /api/quarantine/{name}/restore` body: `{"path":"/scan/restored/file"}` (destination must not exist; parent must be under `SCAN_ROOT`).

Paths must exist and resolve under `SCAN_ROOT`. Scans are serialized (one clamscan at a time); webhook jobs skip freshclam. There is no API authentication — bind to a private network or put a reverse proxy in front if exposure is a concern.

## Behaviour

- **Service:** Stays running; when `SCAN_INTERVAL` > 0, the first periodic scan happens a few seconds after start, then every `SCAN_INTERVAL` seconds. `SCAN_INTERVAL=0` disables automatic scans (on-demand `/api/scan` still works).
- **Webhooks:** Enqueue under `SCAN_ROOT`; rejected if missing or outside root.
- **freshclam:** Periodic jobs honour `RUN_FRESHCLAM`. If freshclam fails, a **warning** notification is sent, then the scan runs with the existing DB. Webhook jobs use `--no-run-freshclam`.
- **Runner exit code:** One-shot runner always exits **0** after a run (success, infected, or error). Use ntfy for alerts. Misconfiguration exits 1.

## systemd

Long-running service example:

**`/etc/systemd/system/clamav-ntfy.service`**

```ini
[Unit]
Description=ClamAV scan service with ntfy notifications
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/clamav-ntfy
Environment=PYTHONPATH=/opt/clamav-ntfy
Environment=NTFY_TOPIC=my-secret-topic
Environment=SCAN_PATH=/home
Environment=SCAN_INTERVAL=86400
Environment=WEBHOOK_PORT=8080
Environment=WEB_DIST=/opt/clamav-ntfy/web
EnvironmentFile=-/etc/default/clamav-ntfy
ExecStart=/usr/bin/python3 -m api
Restart=on-failure
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

Optional secrets in `/etc/default/clamav-ntfy`:

```sh
NTFY_TOPIC=my-secret-topic
NTFY_TOKEN=your-token-if-needed
```

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now clamav-ntfy.service
```

One-shot + timer remains possible by calling `api/clamav-ntfy-runner.sh` instead of the service.

## Docker

The image builds the Nuxt UI, then packs ClamAV, the Python API, runner, and static UI into one container. FastAPI serves `/api/*` and the UI on `/` (port 8080).

**Build** (from repo root):

```sh
docker build -f docker/Dockerfile -t clamav-ntfy .
```

**Run** (long-lived):

```sh
docker run --rm -d \
  -e NTFY_TOPIC=my-topic \
  -e NTFY_TOKEN=optional-token \
  -e SCAN_PATH=/scan \
  -e SCAN_INTERVAL=86400 \
  -e QUARANTINE_PATH=/quarantine \
  -p 8080:8080 \
  -v /path/to/scan:/scan:ro \
  -v /path/to/quarantine:/quarantine \
  clamav-ntfy
```

Open `http://localhost:8080/` for the console.

One-shot override:

```sh
docker run --rm -e NTFY_TOPIC=t \
  --entrypoint /opt/clamav-ntfy/api/clamav-ntfy-runner.sh \
  -v /path/to/scan:/scan:ro \
  clamav-ntfy --no-run-freshclam -- --recursive /scan
```

## Docs

- [Requirements (runner)](docs/ai/requirements/feature-clamav-runner-ntfy.md)
- [Design (runner)](docs/ai/design/feature-clamav-runner-ntfy.md)
- [Requirements (scan service)](docs/ai/requirements/feature-scan-service.md)
- [Design (scan service)](docs/ai/design/feature-scan-service.md)

## License

See [LICENSE](LICENSE).
