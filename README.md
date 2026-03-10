[![CI](https://github.com/davidtaddei/clamav-ntfy/actions/workflows/ci.yml/badge.svg)](https://github.com/davidtaddei/clamav-ntfy/actions/workflows/ci.yml)

# clamav-ntfy

ClamAV runner that parses scan output and sends notifications via [ntfy.sh](https://ntfy.sh). Configurable alerts on completion and on findings; supports systemd and Docker.

## Requirements

- **POSIX shell** (`sh`), `curl`, `clamscan` (and optionally `freshclam`) on `PATH`
- **ntfy:** topic (required); token optional for secret-topic-only setups

## Quick start

```sh
# Topic required; at least one scan target after --
NTFY_TOPIC=your-secret-topic ./clamav-ntfy-runner.sh -- /path/to/scan

# With options: skip freshclam, alert on completion as well
NTFY_TOPIC=your-topic ./clamav-ntfy-runner.sh --no-run-freshclam --alert-on-completion -- --recursive /data
```

## Configuration

| Env var | CLI | Default | Description |
|--------|-----|--------|-------------|
| `NTFY_TOPIC` | `--ntfy-topic` | *(required)* | ntfy topic |
| `NTFY_TOKEN` | `--ntfy-token` | — | Optional; Bearer token. Omit for secret-topic-only. |
| `NTFY_BASE_URL` | `--ntfy-base-url` | `https://ntfy.sh` | Base URL (e.g. self-hosted) |
| `ALERT_ON_COMPLETION` | `--alert-on-completion` / `--no-alert-on-completion` | off | Notify when scan finishes |
| `ALERT_ON_FINDINGS` | `--alert-on-findings` / `--no-alert-on-findings` | on | Notify when infected files found |
| `RUN_FRESHCLAM` | `--run-freshclam` / `--no-run-freshclam` | on | Run freshclam before scan |

CLI overrides env. Boolean env: `1`/`true`/`yes`/`on` = on, `0`/`false`/`no`/`off` = off.

## Behaviour

- **Scan target:** At least one argument after `--` is required (e.g. path to scan). No default path; missing target → usage and exit 1.
- **freshclam:** If enabled and it fails, a **warning** notification is sent, then the scan runs with the existing DB.
- **Exit code:** Script always exits **0** after a run (success, infected, or error). Use ntfy for alerts. Misconfiguration (missing topic/target) exits 1.

## systemd

Example one-shot service plus timer (run daily):

**`/etc/systemd/system/clamav-ntfy.service`**

```ini
[Unit]
Description=ClamAV scan with ntfy notifications
After=network-online.target

[Service]
Type=oneshot
Environment=NTFY_TOPIC=my-secret-topic
Environment=NTFY_TOKEN=
EnvironmentFile=-/etc/default/clamav-ntfy
ExecStart=/opt/clamav-ntfy/clamav-ntfy-runner.sh --no-run-freshclam -- --recursive /home
StandardOutput=journal
StandardError=journal
```

**`/etc/systemd/system/clamav-ntfy.timer`**

```ini
[Unit]
Description=Run ClamAV scan daily

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
```

Optional secrets in `/etc/default/clamav-ntfy`:

```sh
NTFY_TOPIC=my-secret-topic
NTFY_TOKEN=your-token-if-needed
```

Enable and start the timer:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now clamav-ntfy.timer
```

## Docker

The image inherits from the [official ClamAV image](https://hub.docker.com/r/clamav/clamav-debian) and adds curl plus the runner script. Dockerfile lives in `docker/`.

**Build** (from repo root):

```sh
docker build -f docker/Dockerfile -t clamav-ntfy .
```

To pin a specific ClamAV version:

```sh
docker build -f docker/Dockerfile --build-arg CLAMAV_IMAGE=clamav/clamav-debian:1.0 -t clamav-ntfy .
```

**Run**

```sh
docker run --rm \
  -e NTFY_TOPIC=my-topic \
  -e NTFY_TOKEN=optional-token \
  -v /path/to/scan:/scan:ro \
  clamav-ntfy
```

Override defaults via env or by passing args after the image:

```sh
docker run --rm -e NTFY_TOPIC=t -e NTFY_BASE_URL=https://ntfy.example.com \
  clamav-ntfy --no-run-freshclam --alert-on-completion -- --recursive /scan
```

## Unraid (Community Applications)

This image can be used as an **Unraid application** via the Community Applications marketplace by defining a template that:

- Uses the published image, for example: `ghcr.io/davidtaddei/clamav-ntfy:latest`.
- Exposes environment variables as template fields:
  - `NTFY_TOPIC` (required).
  - `NTFY_TOKEN` (optional).
  - `NTFY_BASE_URL` (optional, default `https://ntfy.sh`).
  - Boolean toggles for `ALERT_ON_COMPLETION`, `ALERT_ON_FINDINGS`, and `RUN_FRESHCLAM`.
- Defines a volume mapping for the path to scan, e.g. map an Unraid share to `/scan` (read-only).

A minimal Unraid-style configuration is equivalent to:

```sh
docker run --rm \
  -e NTFY_TOPIC=my-topic \
  -e ALERT_ON_FINDINGS=1 \
  -e RUN_FRESHCLAM=1 \
  -v /mnt/user/my-share:/scan:ro \
  ghcr.io/davidtaddei/clamav-ntfy:latest
```

## Docs

- [Requirements](docs/ai/requirements/feature-clamav-runner-ntfy.md)
- [Design](docs/ai/design/feature-clamav-runner-ntfy.md)

## License

See [LICENSE](LICENSE).
