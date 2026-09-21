"""Scan queue, scheduler, and job execution."""

from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from api.config import Config
from api.models import (
    InfectedFile,
    JobInfo,
    LogEntry,
    QuarantineFile,
    QuarantineListResponse,
    StatusResponse,
)
from api.parsing import parse_clamscan_output
from api.paths import resolve_under_root

LOG_LIMIT = 500


def _iso(ts: float | None = None) -> str:
    if ts is None:
        return datetime.now(tz=timezone.utc).isoformat()
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


@dataclass
class ScanJob:
    id: str
    path: Path | None
    source: str  # periodic | webhook | api
    kind: Literal["scan", "freshclam"]
    run_freshclam: bool
    queued_at: float
    started_at: float | None = None


class ScanService:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._queue: queue.Queue[ScanJob | None] = queue.Queue()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._logs: deque[LogEntry] = deque(maxlen=LOG_LIMIT)
        self.current_job: ScanJob | None = None
        self.last_job: JobInfo | None = None
        self.next_periodic_at: float | None = None
        self._history: deque[JobInfo] = deque(maxlen=max(1, config.job_history_size))
        self._worker = threading.Thread(target=self._worker_loop, name="scan-worker", daemon=True)
        self._scheduler = threading.Thread(
            target=self._scheduler_loop, name="scan-scheduler", daemon=True
        )
        if config.quarantine_path is not None:
            config.quarantine_path.mkdir(parents=True, exist_ok=True)

    def start(self) -> None:
        self._worker.start()
        self._scheduler.start()

    def stop(self) -> None:
        self._stop.set()
        self._queue.put(None)

    def append_log(self, line: str, *, job_id: str | None = None) -> None:
        text = line.rstrip("\n\r")
        if not text:
            return
        entry = LogEntry(ts=_iso(), line=text, job_id=job_id)
        with self._log_lock:
            self._logs.append(entry)

    def logs(self, limit: int = LOG_LIMIT) -> list[LogEntry]:
        capped = max(1, min(limit, LOG_LIMIT))
        with self._log_lock:
            items = list(self._logs)
        if len(items) > capped:
            return items[-capped:]
        return items

    def enqueue(
        self,
        path: Path | None,
        source: str,
        run_freshclam: bool,
        kind: Literal["scan", "freshclam"] = "scan",
    ) -> ScanJob:
        job = ScanJob(
            id=uuid.uuid4().hex,
            path=path,
            source=source,
            kind=kind,
            run_freshclam=run_freshclam,
            queued_at=time.time(),
        )
        self._queue.put(job)
        return job

    def _job_info(
        self,
        job: ScanJob,
        *,
        finished_at: str | None = None,
        ok: bool | None = None,
        scan_status: Literal["ok", "infected", "error", "running", "queued"] | None = None,
        infected_count: int | None = None,
        scanned_count: int | None = None,
        infected_files: list[InfectedFile] | None = None,
        message: str | None = None,
        started_at: str | None = None,
    ) -> JobInfo:
        return JobInfo(
            id=job.id,
            path=str(job.path) if job.path is not None else None,
            source=job.source,
            kind=job.kind,
            queued_at=_iso(job.queued_at),
            started_at=started_at
            if started_at is not None
            else (_iso(job.started_at) if job.started_at else None),
            finished_at=finished_at,
            ok=ok,
            scan_status=scan_status,
            infected_count=infected_count,
            scanned_count=scanned_count,
            infected_files=infected_files or [],
            message=message,
        )

    def status(self) -> StatusResponse:
        with self._lock:
            current = None
            if self.current_job is not None:
                current = self._job_info(
                    self.current_job,
                    scan_status="running",
                    started_at=(
                        _iso(self.current_job.started_at)
                        if self.current_job.started_at
                        else None
                    ),
                )
            return StatusResponse(
                scanning=self.current_job is not None,
                current_job=current,
                queue_length=self._queue.qsize(),
                last_job=self.last_job,
                next_periodic_at=(
                    _iso(self.next_periodic_at) if self.next_periodic_at else None
                ),
                scan_path=str(self.config.scan_path),
                scan_root=str(self.config.scan_root),
                scan_interval=self.config.scan_interval,
                quarantine_enabled=self.config.quarantine_path is not None,
                quarantine_path=(
                    str(self.config.quarantine_path)
                    if self.config.quarantine_path is not None
                    else None
                ),
                freshclam_enabled=True,
            )

    def jobs(self) -> list[JobInfo]:
        with self._lock:
            items = list(self._history)
            if self.current_job is not None:
                current = self._job_info(
                    self.current_job,
                    scan_status="running",
                    started_at=(
                        _iso(self.current_job.started_at)
                        if self.current_job.started_at
                        else None
                    ),
                )
                return [current, *items]
            return items

    def get_job(self, job_id: str) -> JobInfo | None:
        with self._lock:
            if self.current_job is not None and self.current_job.id == job_id:
                return self._job_info(
                    self.current_job,
                    scan_status="running",
                    started_at=(
                        _iso(self.current_job.started_at)
                        if self.current_job.started_at
                        else None
                    ),
                )
            for job in self._history:
                if job.id == job_id:
                    return job
        return None

    def list_quarantine(self) -> QuarantineListResponse:
        qpath = self.config.quarantine_path
        if qpath is None:
            return QuarantineListResponse(enabled=False, path=None, files=[])
        files: list[QuarantineFile] = []
        if qpath.is_dir():
            for entry in sorted(qpath.iterdir(), key=lambda p: p.name.lower()):
                if not entry.is_file():
                    continue
                if entry.name.startswith("."):
                    continue
                stat = entry.stat()
                files.append(
                    QuarantineFile(
                        name=entry.name,
                        size=stat.st_size,
                        modified_at=_iso(stat.st_mtime),
                    )
                )
        return QuarantineListResponse(enabled=True, path=str(qpath), files=files)

    def delete_quarantine_file(self, name: str) -> None:
        path = self._quarantine_file(name)
        path.unlink()

    def restore_quarantine_file(self, name: str, dest: Path) -> Path:
        src = self._quarantine_file(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
        return dest

    def _quarantine_file(self, name: str) -> Path:
        qpath = self.config.quarantine_path
        if qpath is None:
            raise ValueError("quarantine is not enabled")
        if not name or name != Path(name).name or name in (".", ".."):
            raise ValueError("invalid quarantine file name")
        candidate = (qpath / name).resolve()
        try:
            candidate.relative_to(qpath.resolve())
        except ValueError as exc:
            raise ValueError("invalid quarantine file name") from exc
        if not candidate.is_file():
            raise FileNotFoundError(f"quarantine file not found: {name}")
        return candidate

    def _scheduler_loop(self) -> None:
        if self.config.scan_interval <= 0:
            self.next_periodic_at = None
            print("periodic: disabled (SCAN_INTERVAL=0)", flush=True)
            self._stop.wait()
            return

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
            self.enqueue(path, "periodic", self.config.run_freshclam, kind="scan")
            delay = self.config.scan_interval

    def _worker_loop(self) -> None:
        while True:
            job = self._queue.get()
            if job is None:
                break
            job.started_at = time.time()
            with self._lock:
                self.current_job = job
            result = JobInfo(
                id=job.id,
                path=str(job.path) if job.path else None,
                source=job.source,
                kind=job.kind,
                queued_at=_iso(job.queued_at),
                started_at=_iso(job.started_at),
                scan_status="running",
            )
            try:
                if job.kind == "freshclam":
                    result = self._run_freshclam_job(job)
                else:
                    result = self._run_scan_job(job)
            except Exception as exc:  # noqa: BLE001 — keep service alive
                print(f"scan job {job.id} failed: {exc}", file=sys.stderr)
                self.append_log(f"error: {exc}", job_id=job.id)
                result = self._job_info(
                    job,
                    finished_at=_iso(),
                    ok=False,
                    scan_status="error",
                    message=str(exc),
                    started_at=_iso(job.started_at) if job.started_at else None,
                )
            with self._lock:
                self.last_job = result
                self._history.appendleft(result)
                self.current_job = None

    def _run_streaming(
        self,
        cmd: list[str],
        *,
        env: dict[str, str] | None = None,
        job_id: str | None = None,
    ) -> tuple[int, str]:
        chunks: list[str] = []
        proc = subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                chunks.append(line)
                print(line, end="", flush=True)
                self.append_log(line, job_id=job_id)
        finally:
            stdout = proc.stdout
            if stdout is not None and hasattr(stdout, "close"):
                stdout.close()
            returncode = proc.wait()
        return returncode, "".join(chunks)

    def _run_freshclam_job(self, job: ScanJob) -> JobInfo:
        self.append_log(f"freshclam start id={job.id}", job_id=job.id)
        print(f"freshclam start id={job.id}", flush=True)
        returncode, out = self._run_streaming(["freshclam"], job_id=job.id)
        ok = returncode == 0
        end = f"freshclam end id={job.id} exit={returncode}"
        print(end, flush=True)
        self.append_log(end, job_id=job.id)
        message = "Virus database updated." if ok else "freshclam failed — see logs."
        if not ok and out.strip():
            first = next((ln for ln in out.splitlines() if ln.strip()), "")
            if first:
                message = first[:240]
        return self._job_info(
            job,
            finished_at=_iso(),
            ok=ok,
            scan_status="ok" if ok else "error",
            message=message,
            started_at=_iso(job.started_at) if job.started_at else None,
        )

    def _run_scan_job(self, job: ScanJob) -> JobInfo:
        assert job.path is not None
        cmd = [str(self.config.runner_path)]
        if not job.run_freshclam:
            cmd.append("--no-run-freshclam")
        cmd.append("--")
        if self.config.scan_recursive and job.path.is_dir():
            cmd.append("--recursive")
        if self.config.quarantine_path is not None:
            cmd.append(f"--move={self.config.quarantine_path}")
        cmd.append(str(job.path))

        env = os.environ.copy()
        env["NTFY_TOPIC"] = self.config.ntfy_topic
        env["NTFY_TOKEN"] = self.config.ntfy_token
        env["NTFY_BASE_URL"] = self.config.ntfy_base_url
        env["ALERT_ON_COMPLETION"] = self.config.alert_on_completion
        env["ALERT_ON_FINDINGS"] = self.config.alert_on_findings
        env["RUN_FRESHCLAM"] = "1" if job.run_freshclam else "0"

        start = f"scan start id={job.id} source={job.source} path={job.path}"
        print(start, flush=True)
        self.append_log(start, job_id=job.id)
        returncode, output = self._run_streaming(cmd, env=env, job_id=job.id)

        parsed = parse_clamscan_output(output, exit_code=0)
        if (
            parsed.infected_count == 0
            and not parsed.infected_files
            and re.search(r"Scan aborted|ERROR:", output)
        ):
            parsed.scan_status = "error"

        ok = parsed.scan_status != "error"
        end = (
            f"scan end id={job.id} source={job.source} path={job.path} "
            f"status={parsed.scan_status} infected={parsed.infected_count} "
            f"runner_exit={returncode}"
        )
        print(end, flush=True)
        self.append_log(end, job_id=job.id)
        return self._job_info(
            job,
            finished_at=_iso(),
            ok=ok,
            scan_status=parsed.scan_status,
            infected_count=parsed.infected_count,
            scanned_count=parsed.scanned_count,
            infected_files=parsed.infected_files,
            message=(
                f"{parsed.infected_count} infected / {parsed.scanned_count} scanned"
                if parsed.scan_status != "error"
                else "Scan failed or incomplete."
            ),
            started_at=_iso(job.started_at) if job.started_at else None,
        )
