#!/usr/bin/env python3
"""Long-running ClamAV scan service: periodic scans + FastAPI webhooks."""

from __future__ import annotations

import argparse
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# -----------------------------------------------------------------------------
# Config
# -----------------------------------------------------------------------------


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


def _env_int(name: str, default: int) -> int:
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
        default=_env_int("SCAN_INTERVAL", 86400),
        help="Seconds between periodic scans (default: 86400)",
    )
    parser.add_argument(
        "--webhook-host",
        default=os.environ.get("WEBHOOK_HOST", "0.0.0.0"),
        help="Bind address (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--webhook-port",
        type=int,
        default=_env_int("WEBHOOK_PORT", 8080),
        help="Listen port (default: 8080)",
    )
    parser.add_argument(
        "--runner-path",
        default=os.environ.get(
            "RUNNER_PATH",
            "/usr/local/bin/clamav-ntfy-runner.sh",
        ),
        help="Path to clamav-ntfy-runner.sh",
    )
    parser.add_argument(
        "--ntfy-topic",
        default=os.environ.get("NTFY_TOPIC", ""),
        help="ntfy topic (or NTFY_TOPIC)",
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

    if args.scan_interval <= 0:
        print("Error: SCAN_INTERVAL must be > 0.", file=sys.stderr)
        sys.exit(1)

    scan_path = Path(args.scan_path)
    root_raw = args.scan_root.strip() if args.scan_root else str(scan_path)
    scan_root = Path(root_raw)

    scan_recursive = _env_bool("SCAN_RECURSIVE", True)
    if args.no_scan_recursive:
        scan_recursive = False

    run_freshclam = _env_bool("RUN_FRESHCLAM", True)
    if args.no_run_freshclam:
        run_freshclam = False

    runner = Path(args.runner_path)
    if not runner.is_file():
        local = Path(__file__).resolve().parent / "clamav-ntfy-runner.sh"
        if local.is_file():
            runner = local
        else:
            print(f"Error: runner not found: {runner}", file=sys.stderr)
            sys.exit(1)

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
    )


# -----------------------------------------------------------------------------
# API models
# -----------------------------------------------------------------------------


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ScanRequest(BaseModel):
    path: str = Field(..., min_length=1, description="File or directory to scan")


class ScanQueuedResponse(BaseModel):
    status: Literal["queued"] = "queued"
    id: str
    path: str


class JobInfo(BaseModel):
    id: str
    path: str
    source: str
    finished_at: str | None = None
    ok: bool | None = None


class StatusResponse(BaseModel):
    scanning: bool
    current_job: JobInfo | None
    queue_length: int
    last_job: JobInfo | None
    next_periodic_at: str | None
    scan_path: str
    scan_root: str
    scan_interval: int


class ErrorResponse(BaseModel):
    error: str


# -----------------------------------------------------------------------------
# Path safety
# -----------------------------------------------------------------------------


def resolve_under_root(path_str: str, scan_root: Path) -> Path:
    """Resolve path and ensure it stays under scan_root. Raises ValueError."""
    if not path_str or not str(path_str).strip():
        raise ValueError("path is required")

    root = scan_root.resolve()
    candidate = Path(path_str)
    if not candidate.is_absolute():
        candidate = root / candidate

    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ValueError(f"path does not exist: {path_str}") from exc

    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"path outside scan root: {path_str}") from exc

    return resolved


# -----------------------------------------------------------------------------
# Scan queue / worker
# -----------------------------------------------------------------------------


@dataclass
class ScanJob:
    id: str
    path: Path
    source: str  # periodic | webhook
    run_freshclam: bool
    queued_at: float


class ScanService:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._queue: queue.Queue[ScanJob | None] = queue.Queue()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.current_job: ScanJob | None = None
        self.last_job: JobInfo | None = None
        self.next_periodic_at: float | None = None
        self._worker = threading.Thread(target=self._worker_loop, name="scan-worker", daemon=True)
        self._scheduler = threading.Thread(
            target=self._scheduler_loop, name="scan-scheduler", daemon=True
        )

    def start(self) -> None:
        self._worker.start()
        self._scheduler.start()

    def stop(self) -> None:
        self._stop.set()
        self._queue.put(None)

    def enqueue(self, path: Path, source: str, run_freshclam: bool) -> ScanJob:
        job = ScanJob(
            id=uuid.uuid4().hex,
            path=path,
            source=source,
            run_freshclam=run_freshclam,
            queued_at=time.time(),
        )
        self._queue.put(job)
        return job

    def status(self) -> StatusResponse:
        with self._lock:
            current = None
            if self.current_job is not None:
                current = JobInfo(
                    id=self.current_job.id,
                    path=str(self.current_job.path),
                    source=self.current_job.source,
                )
            return StatusResponse(
                scanning=self.current_job is not None,
                current_job=current,
                queue_length=self._queue.qsize(),
                last_job=self.last_job,
                next_periodic_at=(
                    datetime.fromtimestamp(self.next_periodic_at, tz=timezone.utc).isoformat()
                    if self.next_periodic_at
                    else None
                ),
                scan_path=str(self.config.scan_path),
                scan_root=str(self.config.scan_root),
                scan_interval=self.config.scan_interval,
            )

    def _scheduler_loop(self) -> None:
        delay = min(5, self.config.scan_interval)
        while not self._stop.is_set():
            self.next_periodic_at = time.time() + delay
            if self._stop.wait(delay):
                break
            try:
                path = resolve_under_root(str(self.config.scan_path), self.config.scan_root)
            except ValueError as err:
                print(f"periodic: skip — {err}", file=sys.stderr)
                delay = self.config.scan_interval
                continue
            self.enqueue(path, "periodic", self.config.run_freshclam)
            delay = self.config.scan_interval

    def _worker_loop(self) -> None:
        while True:
            job = self._queue.get()
            if job is None:
                break
            with self._lock:
                self.current_job = job
            ok = True
            try:
                self._run_job(job)
            except Exception as exc:  # noqa: BLE001 — keep service alive
                ok = False
                print(f"scan job {job.id} failed: {exc}", file=sys.stderr)
            finished = time.time()
            with self._lock:
                self.last_job = JobInfo(
                    id=job.id,
                    path=str(job.path),
                    source=job.source,
                    finished_at=datetime.fromtimestamp(finished, tz=timezone.utc).isoformat(),
                    ok=ok,
                )
                self.current_job = None

    def _run_job(self, job: ScanJob) -> None:
        cmd = [str(self.config.runner_path)]
        if not job.run_freshclam:
            cmd.append("--no-run-freshclam")
        cmd.append("--")
        if self.config.scan_recursive and job.path.is_dir():
            cmd.append("--recursive")
        cmd.append(str(job.path))

        env = os.environ.copy()
        env["NTFY_TOPIC"] = self.config.ntfy_topic
        env["NTFY_TOKEN"] = self.config.ntfy_token
        env["NTFY_BASE_URL"] = self.config.ntfy_base_url
        env["ALERT_ON_COMPLETION"] = self.config.alert_on_completion
        env["ALERT_ON_FINDINGS"] = self.config.alert_on_findings
        env["RUN_FRESHCLAM"] = "1" if job.run_freshclam else "0"

        print(
            f"scan start id={job.id} source={job.source} path={job.path}",
            flush=True,
        )
        proc = subprocess.run(cmd, env=env, check=False)
        print(
            f"scan end id={job.id} source={job.source} path={job.path} "
            f"exit={proc.returncode}",
            flush=True,
        )


# -----------------------------------------------------------------------------
# FastAPI app
# -----------------------------------------------------------------------------


def create_app(service: ScanService) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        service.stop()

    app = FastAPI(
        title="clamav-ntfy",
        description="Periodic ClamAV scans with ntfy notifications and scan webhooks.",
        version="0.2.0",
        lifespan=lifespan,
    )

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse()

    @app.get("/status", response_model=StatusResponse)
    def status() -> StatusResponse:
        return service.status()

    @app.post(
        "/scan",
        response_model=ScanQueuedResponse,
        status_code=202,
        responses={
            400: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
        },
    )
    def scan(body: ScanRequest) -> ScanQueuedResponse:
        try:
            resolved = resolve_under_root(body.path, service.config.scan_root)
        except ValueError as err:
            msg = str(err)
            if "does not exist" in msg:
                raise HTTPException(status_code=404, detail=msg) from err
            if "outside" in msg:
                raise HTTPException(status_code=403, detail=msg) from err
            raise HTTPException(status_code=400, detail=msg) from err

        job = service.enqueue(resolved, "webhook", run_freshclam=False)
        return ScanQueuedResponse(id=job.id, path=str(resolved))

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(status_code=exc.status_code, content={"error": detail})

    return app


def main(argv: list[str] | None = None) -> int:
    config = load_config(argv)
    try:
        if config.scan_root.exists():
            config.scan_root = config.scan_root.resolve()
        if config.scan_path.exists():
            config.scan_path = config.scan_path.resolve()
    except OSError as exc:
        print(f"Error resolving scan paths: {exc}", file=sys.stderr)
        return 1

    service = ScanService(config)
    service.start()
    app = create_app(service)
    print(
        f"clamav-ntfy-service listening on {config.webhook_host}:{config.webhook_port} "
        f"scan_path={config.scan_path} interval={config.scan_interval}s",
        flush=True,
    )
    uvicorn.run(
        app,
        host=config.webhook_host,
        port=config.webhook_port,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
