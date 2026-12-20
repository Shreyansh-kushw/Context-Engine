import secrets
import aiofiles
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
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Jobs
from app.schema import JobStatusResponse, QueryRequest
from app.services.pipelines import ingestion_pipeline, retrieval_pipeline
from app.utils.auth import get_job_or_403, get_owner_token, verify_api_key
from app.utils.file_validator import MAX_REQUEST_BYTES, MAX_FILE_BYTES, validate_upload

app = FastAPI()

UPLOAD_DIR = Path("upload_files")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://context-engine-alpha.vercel.app", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    if request.method == "POST":
        content_length = request.headers.get("content-length")

        if content_length and int(content_length) > MAX_REQUEST_BYTES:
            # NOTE: We cannot raise HTTPExceptions inside middleware endpoints
            # It will crash the fastapi exception handlers.
            # instead we need to return JSONResponse manually for middleware endpoints.
            # raise HTTPException(status_code=status.HTTP_413_PAYLOAD_TOO_LARGE, detail="File too large. (MAX: 25MB)")

            return JSONResponse(
                status_code=status.HTTP_413_PAYLOAD_TOO_LARGE,
                content={"detail": "Request too large. (MAX: 100MB)"},
            )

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

    if len(files) > 10:
        raise HTTPException(
                    status_code=status.HTTP_413_PAYLOAD_TOO_LARGE,
                    detail="Max allowed 10 files per request.",
                )
    elif not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No file uploaded.",
        )
    else:
        new_job = Jobs(
            job_id=job_id,
            owner_token=owner_token,
            total_files=len(files),
        )

    try:
        db.add(new_job)
        await db.commit()

    except Exception as e:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )

    total_request_bytes= 0
    for index, file in enumerate(files):
        try:
            filename = file.filename
            filepath = UPLOAD_DIR / f"{job_id}{index + 1}{Path(file.filename).suffix}"
            file_bytes = await validate_upload(file, filename, filepath)

            total_request_bytes += file_bytes

            if total_request_bytes > MAX_REQUEST_BYTES:
                if filepath.exists():
                    filepath.unlink()
                raise HTTPException(
                    status_code=status.HTTP_413_PAYLOAD_TOO_LARGE,
                    detail=f"Max allowed size of 100MB per request.",
                )

            background_tasks.add_task(ingestion_pipeline, filename, filepath, job_id, index)

        except HTTPException as exc:

            job = await db.execute(
                select(Jobs).where(Jobs.job_id==job_id)
            ).scalars().first()

            failures = list(job.failed_files or [])
            if isinstance(job.failed_files, dict):
                failures = [job.failed_files]
            failures.append({"filename": filename, "error": str(exc.detail)})
            job.failed_files = failures
            job.status = "Failed"

            try:
                await db.commit()

            except Exception as e:
                await db.rollback()

                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
                )

            raise exc

        except Exception as e:
            # raising standard 500 error if any unknown exceptions are encountered.
            job = await db.execute(
                select(Jobs).where(Jobs.job_id==job_id)
            ).scalars().first()

            failures = list(job.failed_files or [])
            if isinstance(job.failed_files, dict):
                failures = [job.failed_files]
            failures.append({"filename": filename, "error": str(e)})
            job.failed_files = failures
            job.status = "Failed"

            try:
                await db.commit()

            except Exception as e:
                await db.rollback()

                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
                )

            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
            )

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

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=failure_detail or "This document job failed and cannot be queried.",
        )

    if normalized_status != "success":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This document job is still processing. Please wait until indexing completes.",
        )

    job_id = job.job_id

    response = await retrieval_pipeline(query_request.query, job_id, db)
    return response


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
