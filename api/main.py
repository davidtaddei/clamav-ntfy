"""CLI / process entry for the scan service."""

from __future__ import annotations

import sys

import uvicorn

from api.app import create_app
from api.config import load_config
from api.service import ScanService


def main(argv: list[str] | None = None) -> int:
    config = load_config(argv)
    try:
        if config.scan_root.exists():
            config.scan_root = config.scan_root.resolve()
        if config.scan_path.exists():
            config.scan_path = config.scan_path.resolve()
        if config.quarantine_path is not None and config.quarantine_path.exists():
            config.quarantine_path = config.quarantine_path.resolve()
        if config.web_dist is not None and config.web_dist.exists():
            config.web_dist = config.web_dist.resolve()
    except OSError as exc:
        print(f"Error resolving scan paths: {exc}", file=sys.stderr)
        return 1

    service = ScanService(config)
    service.start()
    app = create_app(service)
    print(
        f"clamav-ntfy-service listening on {config.webhook_host}:{config.webhook_port} "
        f"scan_path={config.scan_path} "
        f"interval={'off' if config.scan_interval <= 0 else f'{config.scan_interval}s'} "
        f"quarantine={config.quarantine_path or 'off'} "
        f"web={config.web_dist or 'off'}",
        flush=True,
    )
    uvicorn.run(
        app,
        host=config.webhook_host,
        port=config.webhook_port,
        log_level="info",
    )
    return 0
