"""Service configuration from env and CLI."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path


def env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return int(raw)


@dataclass
class Config:
    ntfy_topic: str
    scan_path: Path
    scan_root: Path
    scan_interval: int
    scan_recursive: bool
    webhook_host: str
    webhook_port: int
    run_freshclam: bool
    runner_path: Path
    alert_on_completion: str
    alert_on_findings: str
    ntfy_token: str
    ntfy_base_url: str
    quarantine_path: Path | None
    cors_origins: list[str]
    job_history_size: int
    web_dist: Path | None


def _default_runner_path() -> Path:
    return Path(__file__).resolve().parent / "clamav-ntfy-runner.sh"


def load_config(argv: list[str] | None = None) -> Config:
    parser = argparse.ArgumentParser(
        description="ClamAV ntfy long-running scan service (periodic + webhooks)."
    )
    parser.add_argument(
        "--scan-path",
        default=os.environ.get("SCAN_PATH", "/scan"),
        help="Path for periodic scans (default: /scan or SCAN_PATH)",
    )
    parser.add_argument(
        "--scan-root",
        default=os.environ.get("SCAN_ROOT", ""),
        help="Allowed root for webhook paths (default: SCAN_ROOT or scan-path)",
    )
    parser.add_argument(
        "--scan-interval",
        type=int,
        default=env_int("SCAN_INTERVAL", 86400),
        help="Seconds between periodic scans; 0 disables automatic scans (default: 86400)",
    )
    parser.add_argument(
        "--webhook-host",
        default=os.environ.get("WEBHOOK_HOST", "0.0.0.0"),
        help="Bind address (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--webhook-port",
        type=int,
        default=env_int("WEBHOOK_PORT", 8080),
        help="Listen port (default: 8080)",
    )
    parser.add_argument(
        "--runner-path",
        default=os.environ.get("RUNNER_PATH", str(_default_runner_path())),
        help="Path to clamav-ntfy-runner.sh",
    )
    parser.add_argument(
        "--ntfy-topic",
        default=os.environ.get("NTFY_TOPIC", ""),
        help="ntfy topic (or NTFY_TOPIC)",
    )
    parser.add_argument(
        "--quarantine-path",
        default=os.environ.get("QUARANTINE_PATH", ""),
        help="Directory for infected files (empty disables quarantine)",
    )
    parser.add_argument(
        "--web-dist",
        default=os.environ.get("WEB_DIST", ""),
        help="Directory of built Nuxt static UI (empty disables)",
    )
    parser.add_argument(
        "--no-scan-recursive",
        action="store_true",
        help="Do not pass --recursive to clamscan for directories",
    )
    parser.add_argument(
        "--no-run-freshclam",
        action="store_true",
        help="Disable freshclam on periodic scans",
    )
    args = parser.parse_args(argv)

    topic = (args.ntfy_topic or "").strip()
    if not topic:
        print(
            "Error: NTFY_TOPIC is required (set env or use --ntfy-topic).",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.scan_interval < 0:
        print("Error: SCAN_INTERVAL must be >= 0 (0 disables periodic scans).", file=sys.stderr)
        sys.exit(1)

    scan_path = Path(args.scan_path)
    root_raw = args.scan_root.strip() if args.scan_root else str(scan_path)
    scan_root = Path(root_raw)

    scan_recursive = env_bool("SCAN_RECURSIVE", True)
    if args.no_scan_recursive:
        scan_recursive = False

    run_freshclam = env_bool("RUN_FRESHCLAM", True)
    if args.no_run_freshclam:
        run_freshclam = False

    runner = Path(args.runner_path)
    if not runner.is_file():
        local = _default_runner_path()
        if local.is_file():
            runner = local
        else:
            print(f"Error: runner not found: {runner}", file=sys.stderr)
            sys.exit(1)

    q_raw = (args.quarantine_path or "").strip()
    quarantine_path = Path(q_raw) if q_raw else None

    web_raw = (args.web_dist or "").strip()
    web_dist = Path(web_raw) if web_raw else None

    cors_raw = os.environ.get("CORS_ORIGINS", "*").strip()
    cors_origins = [o.strip() for o in cors_raw.split(",") if o.strip()] or ["*"]

    return Config(
        ntfy_topic=topic,
        scan_path=scan_path,
        scan_root=scan_root,
        scan_interval=args.scan_interval,
        scan_recursive=scan_recursive,
        webhook_host=args.webhook_host,
        webhook_port=args.webhook_port,
        run_freshclam=run_freshclam,
        runner_path=runner,
        alert_on_completion=os.environ.get("ALERT_ON_COMPLETION", "0"),
        alert_on_findings=os.environ.get("ALERT_ON_FINDINGS", "1"),
        ntfy_token=os.environ.get("NTFY_TOKEN", ""),
        ntfy_base_url=os.environ.get("NTFY_BASE_URL", "https://ntfy.sh"),
        quarantine_path=quarantine_path,
        cors_origins=cors_origins,
        job_history_size=env_int("JOB_HISTORY_SIZE", 100),
        web_dist=web_dist,
    )
