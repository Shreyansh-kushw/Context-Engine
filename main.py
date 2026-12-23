import secrets
import shutil
from pathlib import Path
from typing import Annotated

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Jobs
from app.schema import JobStatusResponse, QueryRequest
from app.services.pipelines import ingestion_pipeline, retrieval_pipeline
from app.utils.auth import get_job_or_403, get_owner_token, verify_api_key
from app.utils.config import settings
from app.utils.errors import (
    BatchTooLargeError,
    DatabaseError,
    EmptyUploadError,
    InternalServerError,
    JobFailedError,
    JobProcessingError,
    RequestTooLargeError,
)
from app.utils.file_validator import (
    MAX_REQUEST_BYTES,
    validate_batch_size,
    validate_file_count,
    validate_upload,
)

app = FastAPI()

UPLOAD_DIR = Path("upload_files")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in settings.cors_origins.split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    if request.method == "POST":
        content_length = request.headers.get("content-length")

        if content_length and (
            not content_length.isascii()
            or not content_length.isdigit()
        ):
            return JSONResponse(
                status_code=400,
                content={"detail": "Invalid Content-Length header."},
            )

        if content_length and int(content_length) > MAX_REQUEST_BYTES:
            error = RequestTooLargeError(MAX_REQUEST_BYTES)
            return JSONResponse(
                status_code=error.status_code,
                content={"detail": error.detail},
            )

        receive = request._receive
        messages = []
        total_bytes = 0

        while True:
            message = await receive()
            messages.append(message)
            total_bytes += len(message.get("body", b""))

            if total_bytes > MAX_REQUEST_BYTES:
                error = RequestTooLargeError(MAX_REQUEST_BYTES)
                return JSONResponse(
                    status_code=error.status_code,
                    content={"detail": error.detail},
                )

            if message["type"] == "http.disconnect" or not message.get("more_body", False):
                break

        async def replay_body():
            if messages:
                return messages.pop(0)
            return await receive()

        request._receive = replay_body

    return await call_next(request)


@app.post("/upload-files")
@limiter.limit("5/minute")
async def upload_file(
    request: Request,
    background_tasks: BackgroundTasks,
    files: Annotated[list[UploadFile], File(description="Files to be analysed.")],
    db: Annotated[AsyncSession, Depends(get_db)],
    api_key: Annotated[str, Depends(verify_api_key)],
    owner_token: Annotated[str, Depends(get_owner_token)],
):
    """Endpoint to upload and ingest documents"""

    job_id = secrets.token_urlsafe(32)  # creating random job ids.

    validate_file_count(files)
    if not files:
        raise EmptyUploadError()

    new_job = Jobs(
        job_id=job_id,
        owner_token=owner_token,
        total_files=len(files),
    )

    try:
        db.add(new_job)
        await db.commit()

    except SQLAlchemyError:
        await db.rollback()
        raise DatabaseError()

    total_request_bytes = 0
    staged_files = []
    filename = "upload"
    filepath = None
    try:
        for index, file in enumerate(files):
            filename = Path(file.filename or "upload").name or "upload"
            filepath = UPLOAD_DIR / job_id / str(index) / filename
            filepath.parent.mkdir(parents=True, exist_ok=True)
            file_bytes = await validate_upload(file, filename, filepath)

            total_request_bytes += file_bytes

            if total_request_bytes > MAX_REQUEST_BYTES:
                if filepath.exists():
                    filepath.unlink()

                raise BatchTooLargeError(MAX_REQUEST_BYTES)
            
            staged_files.append(filepath)

    except HTTPException as exc:
        shutil.rmtree(UPLOAD_DIR / job_id, ignore_errors=True)

        result = await db.execute(
            select(Jobs).where(Jobs.job_id==job_id)
        )
        job = result.scalars().first()

        failures = list(job.failed_files or [])
        if isinstance(job.failed_files, dict):
            failures = [job.failed_files]
        failures.append({"filename": filename, "error": str(exc.detail)})
        job.failed_files = failures
        job.status = "Failed"

        try:
            await db.commit()

        except SQLAlchemyError:
            await db.rollback()

            raise DatabaseError()

        raise

    except Exception as e:  # noqa: BLE001
        # raising standard 500 error if any unknown exceptions are encountered.
        shutil.rmtree(UPLOAD_DIR / job_id, ignore_errors=True)

        result = await db.execute(
            select(Jobs).where(Jobs.job_id==job_id)
        )
        job = result.scalars().first()

        failures = list(job.failed_files or [])
        if isinstance(job.failed_files, dict):
            failures = [job.failed_files]
        failures.append({"filename": filename, "error": str(e)})
        job.failed_files = failures
        job.status = "Failed"

        try:
            await db.commit()

        except SQLAlchemyError:
            await db.rollback()

            raise DatabaseError()

        raise InternalServerError(str(e))

    validate_batch_size(total_request_bytes)
    background_tasks.add_task(ingestion_pipeline, staged_files)

    return {"job_id": str(job_id), "message": "Files uploaded successfully"}


@app.post("/qna")
@limiter.limit("10/minute")
async def ques_answer(
    request: Request,
    query_request: QueryRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    api_key: Annotated[str, Depends(verify_api_key)],
    owner_token: Annotated[str, Depends(get_owner_token)],
):
    """Endpoint to generate response for the asked query"""

    try:
        job = await get_job_or_403(query_request.job_id, owner_token, db)

        normalized_status = (job.status or "").strip().lower()

        if normalized_status == "failed":
            failures = job.failed_files or []
            if isinstance(failures, dict):
                failures = [failures]

            failure_detail = None
            if failures:
                failure_detail = "; ".join(
                    f"{item.get('filename', 'Unknown file')}: {item.get('error', 'Processing failed')}"
                    for item in failures
                    if isinstance(item, dict)
                )

            raise JobFailedError(failure_detail or "This document job failed and cannot be queried.")

        if normalized_status != "success":
            raise JobProcessingError()

        return await retrieval_pipeline(query_request.query, job.job_id, db)
    except SQLAlchemyError as exc:
        raise DatabaseError() from exc


@app.get("/status/{job_id}", response_model=JobStatusResponse)
async def get_status(
    job_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    api_key: Annotated[str, Depends(verify_api_key)],
    owner_token: Annotated[str, Depends(get_owner_token)],
):
    job = await get_job_or_403(job_id, owner_token, db)

    if job.status == "Success":
        message = "Indexing complete"
        progress = 100
        detail = None
    elif job.status == "Failed":
        message = "Processing failed"
        progress = 100 if job.total_files == 0 else min(
            100,
            int((job.succeeded / job.total_files) * 100),
        )
        failures = job.failed_files or []
        if isinstance(failures, dict):
            failures = [failures]
        detail = "; ".join(
            f"{item.get('filename', 'Unknown file')}: {item.get('error', 'Processing failed')}"
            for item in failures
            if isinstance(item, dict)
        ) or None
    else:
        message = "Processing document..."
        progress = 0 if job.total_files == 0 else min(
            100,
            int((job.succeeded / job.total_files) * 100),
        )
        detail = None

    normalized_failures = job.failed_files or None
    if isinstance(normalized_failures, dict):
        normalized_failures = [normalized_failures]

    return JobStatusResponse(
        job_id=job.job_id,
        status=job.status,
        message=message,
        progress=progress,
        succeeded=job.succeeded,
        total_files=job.total_files,
        failed_files=normalized_failures,
        detail=detail,
    )
