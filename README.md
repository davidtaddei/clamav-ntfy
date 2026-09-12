[![CI](https://github.com/davidtaddei/clamav-ntfy/actions/workflows/ci.yml/badge.svg)](https://github.com/davidtaddei/clamav-ntfy/actions/workflows/ci.yml)

# clamav-ntfy

Long-running ClamAV scan service with [ntfy.sh](https://ntfy.sh) notifications. Periodically scans a configured path and exposes a FastAPI HTTP API for on-demand file/directory scans. A one-shot runner script remains available for ad-hoc or Job-style use.

## Requirements

- **Service:** Python 3 with deps from `requirements.txt` (FastAPI, uvicorn, Pydantic), plus `curl`, `clamscan` (and optionally `freshclam`) on `PATH`
- **One-shot runner:** POSIX shell (`sh`), same ClamAV/`curl` deps
- **ntfy:** topic (required); token optional for secret-topic-only setups

## Quick start (service)

```sh
pip install -r requirements.txt

# Long-running: periodic /scan every day + API on :8080
NTFY_TOPIC=your-secret-topic SCAN_PATH=/data \
  ./clamav_ntfy_service.py --scan-interval 3600 --webhook-port 8080

# Trigger an on-demand scan
curl -sS -X POST http://127.0.0.1:8080/scan \
  -H 'Content-Type: application/json' \
  -d '{"path":"/data/downloads/file.bin"}'
```

OpenAPI docs: `http://127.0.0.1:8080/docs`

## Quick start (one-shot runner)

```sh
NTFY_TOPIC=your-secret-topic ./clamav-ntfy-runner.sh -- /path/to/scan

NTFY_TOPIC=your-topic ./clamav-ntfy-runner.sh --no-run-freshclam --alert-on-completion -- --recursive /data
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
| `SCAN_INTERVAL` | `--scan-interval` | `86400` | Seconds between periodic scans |
| `SCAN_RECURSIVE` | `--no-scan-recursive` | on | Pass `--recursive` for directory scans |
| `WEBHOOK_HOST` | `--webhook-host` | `0.0.0.0` | Bind address |
| `WEBHOOK_PORT` | `--webhook-port` | `8080` | Listen port |
| `RUNNER_PATH` | `--runner-path` | `/usr/local/bin/clamav-ntfy-runner.sh` | Path to one-shot runner |

CLI overrides env. Boolean env: `1`/`true`/`yes`/`on` = on, `0`/`false`/`no`/`off` = off.

## HTTP API

FastAPI app with Pydantic request/response models (see `/docs` for the interactive schema).

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Liveness (`{"status":"ok"}`) |
| `GET` | `/status` | Queue / current / last job |
| `POST` | `/scan` | Queue scan of a file or directory |

`POST /scan` body (JSON): `{"path":"/scan/foo"}`. Response `202` with `{"status":"queued","id":"…","path":"…"}`.

Paths must exist and resolve under `SCAN_ROOT`. Scans are serialized (one clamscan at a time); webhook jobs skip freshclam. There is no API authentication — bind to a private network or put a reverse proxy in front if exposure is a concern.

## Behaviour

- **Service:** Stays running; first periodic scan happens a few seconds after start, then every `SCAN_INTERVAL` seconds.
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
Environment=NTFY_TOPIC=my-secret-topic
Environment=SCAN_PATH=/home
Environment=SCAN_INTERVAL=86400
Environment=WEBHOOK_PORT=8080
EnvironmentFile=-/etc/default/clamav-ntfy
ExecStart=/opt/clamav-ntfy/clamav_ntfy_service.py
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

One-shot + timer remains possible by calling `clamav-ntfy-runner.sh` instead of the service.

## Docker

The image inherits from the [official ClamAV image](https://hub.docker.com/r/clamav/clamav-debian) and adds curl, Python 3, FastAPI deps, the runner, and the service. Dockerfile lives in `docker/`.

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
  -p 8080:8080 \
  -v /path/to/scan:/scan:ro \
  clamav-ntfy
```

One-shot override:

```sh
docker run --rm -e NTFY_TOPIC=t \
  --entrypoint /usr/local/bin/clamav-ntfy-runner.sh \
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
