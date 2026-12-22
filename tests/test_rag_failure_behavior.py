from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import status
from sqlalchemy.exc import SQLAlchemyError
from tenacity import RetryError

from app.services import pipelines
from app.services.retrieval_stages import retrieve_vector
from app.utils.errors import DatabaseError, ProviderError


class EmptyScalars:
    def all(self):
        return []


class EmptyResult:
    def scalars(self):
        return EmptyScalars()


@pytest.mark.asyncio
async def test_empty_retrieval_abstains_without_calling_llm(monkeypatch):
    monkeypatch.setattr(pipelines.embedder, "generate_embeddings", lambda _: [0.0] * 768)
    monkeypatch.setattr(pipelines, "rerank", Mock())
    generate_response = AsyncMock()
    monkeypatch.setattr(pipelines, "generate_response", generate_response)

    db = AsyncMock()
    db.scalar.return_value = True
    db.execute.return_value = EmptyResult()

    result = await pipelines.retrieval_pipeline("What is this about?", "job-1", db)

    assert result == {
        "answer": "No relevant evidence was found in the uploaded documents.",
        "sources": [],
    }
    generate_response.assert_not_awaited()


@pytest.mark.asyncio
async def test_exhausted_provider_retries_return_stable_error(monkeypatch):
    monkeypatch.setattr(pipelines.embedder, "generate_embeddings", lambda _: [0.0] * 768)
    monkeypatch.setattr(pipelines, "reciprocal_rank_fusion", lambda _: [object()])
    monkeypatch.setattr(pipelines, "rerank", lambda _query, chunks: chunks)
    retry_error = RetryError(last_attempt=Mock())
    monkeypatch.setattr(
        pipelines,
        "generate_response",
        AsyncMock(side_effect=retry_error),
    )

    db = AsyncMock()
    db.scalar.return_value = True
    db.execute.return_value = EmptyResult()

    with pytest.raises(ProviderError) as error:
        await pipelines.retrieval_pipeline("Question", "job-1", db)

    assert error.value.status_code == status.HTTP_502_BAD_GATEWAY
    assert error.value.detail == {
        "code": "PROVIDER_ERROR",
        "message": "The language model provider is temporarily unavailable. Please try again later.",
    }


@pytest.mark.asyncio
async def test_retrieval_database_errors_do_not_expose_exception_details(monkeypatch):
    monkeypatch.setattr(pipelines.embedder, "generate_embeddings", lambda _: [0.0] * 768)
    db = AsyncMock()
    db.scalar.side_effect = SQLAlchemyError("secret database connection details")

    with pytest.raises(DatabaseError) as error:
        await pipelines.retrieval_pipeline("Question", "job-1", db)

    assert error.value.detail == {
        "code": "DATABASE_ERROR",
        "message": "A database operation failed.",
    }


@pytest.mark.asyncio
async def test_vector_retrieval_enables_iterative_hnsw_scan():
    db = AsyncMock()
    db.execute.side_effect = [Mock(), Mock(), EmptyResult()]

    await retrieve_vector([0.0] * 768, "job-1", db)

    assert "hnsw.ef_search = 100" in str(db.execute.call_args_list[0].args[0])
    assert "hnsw.iterative_scan" in str(db.execute.call_args_list[1].args[0])
    assert "strict_order" in str(db.execute.call_args_list[1].args[0])
    assert "chunks.job_id" in str(db.execute.call_args_list[2].args[0])