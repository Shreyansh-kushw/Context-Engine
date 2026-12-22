from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.models import Chunks

VECTOR_DISTANCE_THRESHOLD = 0.5
VECTOR_CANDIDATE_LIMIT = 20
KEYWORD_CANDIDATE_LIMIT = 20


async def retrieve_vector(
    query_embedding: list[float], job_id: str, db: AsyncSession
) -> list[Chunks]:
    await db.execute(text("SET LOCAL hnsw.ef_search = 100"))
    await db.execute(text("SET LOCAL hnsw.iterative_scan = 'strict_order'"))

    distance = Chunks.embedding.cosine_distance(query_embedding)
    result = await db.execute(
        select(Chunks)
        .where(Chunks.job_id == job_id)
        .where(distance < VECTOR_DISTANCE_THRESHOLD)
        .order_by(distance)
        .limit(VECTOR_CANDIDATE_LIMIT)
        .options(load_only(Chunks.id, Chunks.source_filename, Chunks.chunk_text))
    )
    return list(result.scalars().all())


async def retrieve_keyword(query: str, job_id: str, db: AsyncSession) -> list[Chunks]:
    tsquery = func.websearch_to_tsquery("english", query)
    result = await db.execute(
        select(Chunks)
        .where(Chunks.job_id == job_id)
        .where(Chunks.chunk_tsv.op("@@")(tsquery))
        .order_by(func.ts_rank_cd(Chunks.chunk_tsv, tsquery).desc())
        .limit(KEYWORD_CANDIDATE_LIMIT)
    )
    return list(result.scalars().all())