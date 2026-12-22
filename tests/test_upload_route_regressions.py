from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import BackgroundTasks, HTTPException
from starlette.requests import Request

import main


class MemoryUpload:
    def __init__(self, filename, data: bytes):
        self.filename = filename
        self.data = data
        self.offset = 0

    async def read(self, size=-1):
        if self.offset >= len(self.data):
            return b""
        if size < 0:
            size = len(self.data) - self.offset
        chunk = self.data[self.offset:self.offset + size]
        self.offset += len(chunk)
        return chunk


def make_database(job=None):
    db = Mock()
    db.add = Mock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    result = SimpleNamespace(
        scalars=lambda: SimpleNamespace(first=lambda: job)
    )
    db.execute = AsyncMock(return_value=result)
    return db


async def call_upload(files, db, background_tasks):
    return await main.upload_file.__wrapped__(
        request=Mock(),
        background_tasks=background_tasks,
        files=files,
        db=db,
        api_key="test",
        owner_token="owner",
    )


@pytest.mark.asyncio
async def test_failed_upload_marks_job_failed_and_removes_staged_files(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(main.secrets, "token_urlsafe", lambda _: "batch-id")
    job = SimpleNamespace(failed_files=[], status="Processing")
    db = make_database(job)

    with pytest.raises(HTTPException):
        await call_upload(
            [
                MemoryUpload("good.txt", b"valid text"),
                MemoryUpload(None, b"invalid filename"),
            ],
            db,
            BackgroundTasks(),
        )

    assert job.status == "Failed"
    assert job.failed_files[0]["filename"] == "upload"
    assert not (tmp_path / "batch-id").exists()


@pytest.mark.asyncio
async def test_duplicate_basenames_get_distinct_staging_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(main.secrets, "token_urlsafe", lambda _: "batch-id")
    background_tasks = BackgroundTasks()

    await call_upload(
        [
            MemoryUpload("same.txt", b"first"),
            MemoryUpload("same.txt", b"second"),
        ],
        make_database(),
        background_tasks,
    )

    staged_paths = background_tasks.tasks[0].args[0]
    assert staged_paths[0].name == staged_paths[1].name == "same.txt"
    assert staged_paths[0] != staged_paths[1]
    assert all(path.exists() for path in staged_paths)


def make_request(headers, chunks):
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": headers,
        "server": ("test", 80),
        "client": ("test", 1234),
    }
    pending = iter(chunks)

    async def receive():
        return next(pending)

    return Request(scope, receive=receive)


@pytest.mark.asyncio
async def test_chunked_body_is_size_limited_and_replayed(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "MAX_REQUEST_BYTES", 5)
    request = make_request(
        [(b"transfer-encoding", b"chunked")],
        [
            {"type": "http.request", "body": b"abc", "more_body": True},
            {"type": "http.request", "body": b"def", "more_body": False},
        ],
    )
    called = False

    async def next_handler(_request):
        nonlocal called
        called = True
        raise AssertionError("oversized request reached the endpoint")

    response = await main.limit_request_size(request, next_handler)

    assert response.status_code == 413
    assert not called


@pytest.mark.asyncio
async def test_malformed_content_length_returns_400(monkeypatch):
    monkeypatch.setattr(main, "MAX_REQUEST_BYTES", 5)
    request = make_request(
        [(b"content-length", b"not-a-number")],
        [{"type": "http.request", "body": b"", "more_body": False}],
    )

    response = await main.limit_request_size(request, Mock())

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_under_limit_body_is_replayed_to_endpoint(monkeypatch):
    monkeypatch.setattr(main, "MAX_REQUEST_BYTES", 5)
    request = make_request(
        [(b"transfer-encoding", b"chunked")],
        [{"type": "http.request", "body": b"text", "more_body": False}],
    )

    async def next_handler(replayed_request):
        assert await replayed_request.body() == b"text"
        return SimpleNamespace(status_code=200)

    response = await main.limit_request_size(request, next_handler)

    assert response.status_code == 200