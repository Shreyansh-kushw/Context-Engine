from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Computed, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Chunks(Base):
    """Chunks table model for the database"""

    __tablename__ = "chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    job_id: Mapped[str] = mapped_column(
        String, unique=False, nullable=False, index=True
    )

    source_filename: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    chunk_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )


    embedding: Mapped[Vector] = mapped_column(
        Vector(768),
        nullable=False,
    )

    # creating the TSVECTOR column
    chunk_tsv: Mapped[TSVECTOR] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', chunk_text)", persisted=True),
        nullable=True,
    )

    __table_args__ = (
        Index("ix_chunks_tsv", "chunk_tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class Jobs(Base):
    __tablename__ = "jobs"
    job_id: Mapped[str] = mapped_column(String, primary_key=True)
    owner_token: Mapped[str] = mapped_column(String, index=True, nullable=False)
    total_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    succeeded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_files: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String, nullable=False, default="Processing")
