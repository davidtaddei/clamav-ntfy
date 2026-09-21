"""FastAPI application factory: API routes + optional static web UI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api.models import (
    DeleteResponse,
    ErrorResponse,
    FreshclamQueuedResponse,
    HealthResponse,
    JobInfo,
    JobsResponse,
    LogsResponse,
    QuarantineListResponse,
    RestoreRequest,
    RestoreResponse,
    ScanQueuedResponse,
    ScanRequest,
    StatusResponse,
)
from api.paths import resolve_destination_under_root, resolve_under_root
from api.service import LOG_LIMIT, ScanService


def _build_api_router(service: ScanService) -> APIRouter:
    router = APIRouter()

    @router.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse()

    @router.get("/status", response_model=StatusResponse)
    def status() -> StatusResponse:
        return service.status()

    @router.get("/jobs", response_model=JobsResponse)
    def jobs() -> JobsResponse:
        return JobsResponse(jobs=service.jobs())

    @router.get("/logs", response_model=LogsResponse)
    def logs(limit: int = LOG_LIMIT) -> LogsResponse:
        capped = max(1, min(limit, LOG_LIMIT))
        return LogsResponse(limit=capped, entries=service.logs(capped))

    @router.get("/jobs/{job_id}", response_model=JobInfo)
    def job_detail(job_id: str) -> JobInfo:
        job = service.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"job not found: {job_id}")
        return job

    @router.post(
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

        job = service.enqueue(resolved, "webhook", run_freshclam=False, kind="scan")
        return ScanQueuedResponse(id=job.id, path=str(resolved))

    @router.post(
        "/freshclam",
        response_model=FreshclamQueuedResponse,
        status_code=202,
    )
    def freshclam() -> FreshclamQueuedResponse:
        job = service.enqueue(None, "api", run_freshclam=True, kind="freshclam")
        return FreshclamQueuedResponse(id=job.id)

    @router.get("/quarantine", response_model=QuarantineListResponse)
    def quarantine_list() -> QuarantineListResponse:
        return service.list_quarantine()

    @router.delete(
        "/quarantine/{name}",
        response_model=DeleteResponse,
        responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    def quarantine_delete(name: str) -> DeleteResponse:
        try:
            service.delete_quarantine_file(name)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err)) from err
        except FileNotFoundError as err:
            raise HTTPException(status_code=404, detail=str(err)) from err
        return DeleteResponse(name=name)

    @router.post(
        "/quarantine/{name}/restore",
        response_model=RestoreResponse,
        responses={
            400: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
        },
    )
    def quarantine_restore(name: str, body: RestoreRequest) -> RestoreResponse:
        try:
            dest = resolve_destination_under_root(body.path, service.config.scan_root)
            restored = service.restore_quarantine_file(name, dest)
        except ValueError as err:
            msg = str(err)
            if "outside" in msg:
                raise HTTPException(status_code=403, detail=msg) from err
            if "not found" in msg or "does not exist" in msg:
                raise HTTPException(status_code=404, detail=msg) from err
            raise HTTPException(status_code=400, detail=msg) from err
        except FileNotFoundError as err:
            raise HTTPException(status_code=404, detail=str(err)) from err
        return RestoreResponse(name=name, path=str(restored))

    return router


def _mount_web_ui(app: FastAPI, web_dist: Path) -> None:
    root = web_dist.resolve()
    assets = root / "_nuxt"
    if assets.is_dir():
        app.mount("/_nuxt", StaticFiles(directory=str(assets)), name="nuxt-assets")

    index = root / "index.html"

    @app.get("/")
    async def spa_index() -> FileResponse:
        return FileResponse(index)

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str) -> FileResponse:
        candidate = (root / full_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return FileResponse(index)
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(service: ScanService) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        service.stop()

    app = FastAPI(
        title="clamav-ntfy",
        description="Periodic ClamAV scans with ntfy notifications and a management API.",
        version="0.3.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=service.config.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api_router = _build_api_router(service)
    # Preferred prefix for the web UI; root paths kept for curl / backward compat.
    app.include_router(api_router)
    app.include_router(api_router, prefix="/api")

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(status_code=exc.status_code, content={"error": detail})

    web_dist = service.config.web_dist
    if web_dist is not None and web_dist.is_dir() and (web_dist / "index.html").is_file():
        _mount_web_ui(app, web_dist.resolve())

    return app
