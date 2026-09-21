"""Pydantic request/response models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ScanRequest(BaseModel):
    path: str = Field(..., min_length=1, description="File or directory to scan")


class ScanQueuedResponse(BaseModel):
    status: Literal["queued"] = "queued"
    id: str
    path: str


class FreshclamQueuedResponse(BaseModel):
    status: Literal["queued"] = "queued"
    id: str


class InfectedFile(BaseModel):
    path: str
    signature: str


class JobInfo(BaseModel):
    id: str
    path: str | None = None
    source: str
    kind: Literal["scan", "freshclam"] = "scan"
    queued_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    ok: bool | None = None
    scan_status: Literal["ok", "infected", "error", "running", "queued"] | None = None
    infected_count: int | None = None
    scanned_count: int | None = None
    infected_files: list[InfectedFile] = Field(default_factory=list)
    message: str | None = None


class StatusResponse(BaseModel):
    scanning: bool
    current_job: JobInfo | None
    queue_length: int
    last_job: JobInfo | None
    next_periodic_at: str | None
    scan_path: str
    scan_root: str
    scan_interval: int
    quarantine_enabled: bool
    quarantine_path: str | None
    freshclam_enabled: bool


class JobsResponse(BaseModel):
    jobs: list[JobInfo]


class QuarantineFile(BaseModel):
    name: str
    size: int
    modified_at: str


class QuarantineListResponse(BaseModel):
    enabled: bool
    path: str | None
    files: list[QuarantineFile]


class RestoreRequest(BaseModel):
    path: str = Field(
        ...,
        min_length=1,
        description="Destination path under scan root (file path)",
    )


class RestoreResponse(BaseModel):
    status: Literal["restored"] = "restored"
    name: str
    path: str


class DeleteResponse(BaseModel):
    status: Literal["deleted"] = "deleted"
    name: str


class LogEntry(BaseModel):
    ts: str
    line: str
    job_id: str | None = None


class LogsResponse(BaseModel):
    limit: int
    entries: list[LogEntry]


class ErrorResponse(BaseModel):
    error: str
