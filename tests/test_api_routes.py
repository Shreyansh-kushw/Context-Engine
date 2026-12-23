from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import main
from app.database import get_db

API_KEY = "test-api-key"
OWNER = "owner-1"
OTHER_OWNER = "owner-2"


@pytest.fixture
def make_client():
    clients: list[TestClient] = []

    def _make(jobs: dict[str, SimpleNamespace] | None = None):
        store = jobs or {}
        db = AsyncMock()
        db.get.side_effect = lambda _model, job_id: store.get(job_id)

        async def _override_get_db():
            yield db

        main.app.dependency_overrides[get_db] = _override_get_db
        client = TestClient(main.app)
        clients.append(client)
        return client

    yield _make

    for client in clients:
        client.close()
    main.app.dependency_overrides.clear()


def test_invalid_api_key_rejected(make_client):
    client = make_client()
    res = client.get(
        "/status/job-1",
        headers={"X-API-KEY": "wrong", "X-OWNER-TOKEN": OWNER},
    )
    assert res.status_code == 401
    assert res.json()["detail"]["code"] == "INVALID_API_KEY"


def test_missing_auth_headers_rejected(make_client):
    client = make_client()
    assert client.get("/status/job-1").status_code == 401


def test_status_returns_403_for_missing_or_other_owner_job(make_client):
    job = SimpleNamespace(
        job_id="job-1",
        owner_token=OWNER,
        status="Success",
        total_files=1,
        succeeded=1,
        failed_files=[],
    )
    client = make_client({"job-1": job})

    missing = client.get(
        "/status/nope",
        headers={"X-API-KEY": API_KEY, "X-OWNER-TOKEN": OWNER},
    )
    assert missing.status_code == 403
    assert missing.json()["detail"]["code"] == "JOB_NOT_FOUND_OR_FORBIDDEN"

    forbidden = client.get(
        "/status/job-1",
        headers={"X-API-KEY": API_KEY, "X-OWNER-TOKEN": OTHER_OWNER},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"]["code"] == "JOB_NOT_FOUND_OR_FORBIDDEN"


def test_status_returns_job_status_response(make_client):
    job = SimpleNamespace(
        job_id="job-1",
        owner_token=OWNER,
        status="Success",
        total_files=2,
        succeeded=2,
        failed_files=[],
    )
    client = make_client({"job-1": job})
    res = client.get(
        "/status/job-1",
        headers={"X-API-KEY": API_KEY, "X-OWNER-TOKEN": OWNER},
    )
    assert res.status_code == 200
    assert res.json() == {
        "job_id": "job-1",
        "status": "Success",
        "message": "Indexing complete",
        "progress": 100,
        "succeeded": 2,
        "total_files": 2,
        "failed_files": None,
        "detail": None,
    }


def test_qna_ownership_and_status_guards(make_client, monkeypatch):
    jobs = {
        "processing": SimpleNamespace(
            job_id="processing",
            owner_token=OWNER,
            status="Processing",
            failed_files=[],
        ),
        "failed": SimpleNamespace(
            job_id="failed",
            owner_token=OWNER,
            status="Failed",
            failed_files=[{"filename": "bad.pdf", "error": "Invalid PDF"}],
        ),
        "done": SimpleNamespace(
            job_id="done",
            owner_token=OWNER,
            status="Success",
            failed_files=[],
        ),
    }
    monkeypatch.setattr(
        main,
        "retrieval_pipeline",
        AsyncMock(return_value={"answer": "ok", "sources": []}),
    )
    client = make_client(jobs)
    headers = {"X-API-KEY": API_KEY, "X-OWNER-TOKEN": OWNER}

    other = client.post(
        "/qna",
        json={"query": "q", "job_id": "done"},
        headers={"X-API-KEY": API_KEY, "X-OWNER-TOKEN": OTHER_OWNER},
    )
    assert other.status_code == 403

    processing = client.post(
        "/qna",
        json={"query": "q", "job_id": "processing"},
        headers=headers,
    )
    assert processing.status_code == 409
    assert processing.json()["detail"]["code"] == "JOB_PROCESSING"

    failed = client.post(
        "/qna",
        json={"query": "q", "job_id": "failed"},
        headers=headers,
    )
    assert failed.status_code == 409
    assert failed.json()["detail"]["code"] == "JOB_FAILED"

    success = client.post(
        "/qna",
        json={"query": "q", "job_id": "done"},
        headers=headers,
    )
    assert success.status_code == 200
    assert success.json() == {"answer": "ok", "sources": []}


def test_upload_rejects_too_many_files(make_client):
    client = make_client()
    files = [("files", (f"f{i}.txt", b"hello", "text/plain")) for i in range(11)]
    res = client.post(
        "/upload-files",
        files=files,
        headers={"X-API-KEY": API_KEY, "X-OWNER-TOKEN": OWNER},
    )
    assert res.status_code == 413
    assert res.json()["detail"]["code"] == "TOO_MANY_FILES"
