from pathlib import Path
from PIL import Image

import fitz
import groq
import magic
import multiprocessing
from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import (
    EasyOcrOptions,
    PdfPipelineOptions,
)
from docling.document_converter import DocumentConverter, PdfFormatOption
from fastapi import HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import RetryError

from app.models import Chunks
from app.services import embedder
from app.services.chunker import chunker, generate_chunks
from app.services.llm_service import NO_EVIDENCE_ANSWER, generate_response
from app.utils.retrieval_utils import reciprocal_rank_fusion
from app.utils.config import settings
from app.services.reranker_service import rerank
from app.database import AsyncSessionLocal
from app.models import Jobs
from app.utils.errors import (
    DatabaseError,
    EmptyPdfError,
    EncryptedPdfError,
    FileContentTooLargeError,
    MalformedPdfError,
    PasswordProtectedPdfError,
    TooManyPdfPagesError,
    UnsupportedFileTypeError,
    JobNotFoundByIdError,
    CorruptedImageError,
    ImageTooLargeError,
    ProviderError,
)

max_pdf_pages = settings.max_pdf_pages

# Helper Pipelines



def pdf_pipeline(
    filepath: Path, filename: str
):
    """Processes a PDF file and returns the chunks of the extracted text"""

    # initializing the PDF pipeline
    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = True
    pipeline_options.ocr_options = EasyOcrOptions()

    # initializing the docling converter
    converter = DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(
                pipeline_options=pipeline_options,
                backend=PyPdfiumDocumentBackend,  # Using PyPdfiumDocumentBackend to fix utf-8 codec error
            )
        }
    )

    try:
        doc = fitz.open(filepath)
    except Exception:
        raise MalformedPdfError(filename)

    try:
        # 1. Check password protection first (metadata/page_count can be restricted before auth)
        if doc.needs_pass:
            raise PasswordProtectedPdfError(filename)

        # 2. Check encryption (e.g., owner-password / permission-restricted PDFs)
        if (doc.metadata or {}).get("encryption"):
            raise EncryptedPdfError(filename)

        # 3. Check page count & catch 0-page/broken documents
        page_count = doc.page_count
        if page_count == 0:
            raise EmptyPdfError(filename)

        if page_count > max_pdf_pages:
            raise TooManyPdfPagesError(filename, page_count, max_pdf_pages)

        # Optional: touch the first page to catch delayed xref/stream corruption
        _ = doc[0]

    except HTTPException:
        raise
    except Exception:
        raise MalformedPdfError(filename)
    finally:
        doc.close()

    # checking if there is any need for batching.
    batching = True if page_count > 10 else False

    if batching:  # batching logic
        total_size=0
        final_chunks = []
        for start in range(1, page_count + 1, 10):
            end = min(start + 9, page_count)
            print(f"Processing pages: {start}-{end}")

            result = converter.convert(filepath, page_range=(start, end))
            total_size += len(result.document.export_to_markdown().encode("utf-8"))
            if total_size > settings.max_extracted_text_bytes:
                raise FileContentTooLargeError(filename, size)
            chunks = generate_chunks(dl_doc=result.document)
            final_chunks.extend(chunks)

        return final_chunks

    result = converter.convert(filepath)

    if (size := len(result.document.export_to_markdown().encode("utf-8"))) > settings.max_extracted_text_bytes:
        raise FileContentTooLargeError(filename, size)

    return generate_chunks(dl_doc=result.document)


def image_and_text_pipeline(filepath: Path):
    """Processes text and image files and returns extracted chunks."""

    converter = DocumentConverter()
    image_extensions = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif"}

    if filepath.suffix.lower() in image_extensions:
        try:
            with Image.open(filepath) as img:
                width, height = img.size
                img.verify()
        except Exception:
            raise CorruptedImageError(filepath.name)

        if width > settings.max_image_width or height > settings.max_image_height:
            raise ImageTooLargeError(
                filepath.name,
                width,
                height,
                settings.max_image_width,
                settings.max_image_height,
            )

    try:
        result = converter.convert(filepath)
    except Exception:
        if filepath.suffix.lower() in image_extensions:
            raise CorruptedImageError(filepath.name)
        raise

    if (size := len(result.document.export_to_markdown().encode("utf-8"))) > settings.max_extracted_text_bytes:
        raise FileContentTooLargeError(filename, size)

    return generate_chunks(dl_doc=result.document)


# Main data ingestion pipeline


async def ingestion_pipeline(filepaths: list[Path]):
    """The main ingest data pipeline"""

    for filepath in filepaths:
        filename = filepath.name
        job_id = filepath.name[:43]

        try:
            # getting the filename and filetype
            file_ext = filepath.suffix

            # calling the proper pipeline based on filetype
            if file_ext.lower() == ".pdf":  # pdf pipeline
                chunks = pdf_pipeline(filepath, filename)

            elif file_ext.lower() in {
                ".txt",
                ".jpg",
                ".jpeg",
                ".png",
                ".gif",
                ".bmp",
                ".webp",
                ".tiff",
                ".tif",
            }:  # image and text pipeline
                chunks = image_and_text_pipeline(filepath)

            else:  # unsupported file type
                raise UnsupportedFileTypeError(filename)

            # generating embeddings and adding to the table in database
            embeddings = embedder.generate_embeddings(
                [chunker.contextualize(chunk) for chunk in chunks]
            )

            async with AsyncSessionLocal() as db:
                for chunk, embedding in zip(chunks, embeddings):
                    new_chunk_field = Chunks(
                        job_id=job_id,
                        source_filename=filename,
                        chunk_text=chunker.contextualize(chunk),
                        embedding=embedding,
                    )

                    db.add(new_chunk_field)

                try:
                    await db.commit()

                except Exception as commit_error:
                    await db.rollback()
                    raise DatabaseError()

        except Exception as e:
            async with AsyncSessionLocal() as db:
                result = await db.execute(
                    select(Jobs).where(Jobs.job_id == job_id)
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

                except Exception as commit_error:
                    await db.rollback()
                    raise DatabaseError()

            if isinstance(e, HTTPException):
                raise e
            raise DatabaseError()

        else:
            async with AsyncSessionLocal() as db:
                job = await db.execute(
                    select(Jobs).where(Jobs.job_id == job_id)
                )
                job = job.scalars().first()

                job.succeeded += 1

                if job.succeeded == job.total_files:
                    job.status = "Success"

                try:
                    await db.commit()

                except Exception as e:
                    await db.rollback()
                    raise DatabaseError()

        finally:
            # Clean up local file from upload_files directory
            if filepath.exists():
                filepath.unlink(missing_ok=True)


# Main retrieval pipeline


async def retrieval_pipeline(query: str, job_id: str, db: AsyncSession):
    """Main retrieval pipeline"""

    # generating embeddings for the query
    query_embedding = embedder.generate_embeddings(query)

    try:
        stmt = select(Jobs).where(Jobs.job_id == job_id).exists()
        job_exists = await db.scalar(select(stmt))

        if not job_exists:
            raise JobNotFoundByIdError()

        vector_search = await db.execute(
            select(Chunks)
            .where(Chunks.job_id == job_id)
            .where(Chunks.embedding.cosine_distance(query_embedding) < 0.5)
            .order_by(Chunks.embedding.cosine_distance(query_embedding))
            .limit(20)
        )
        vector_search_results = vector_search.scalars().all()

        keyword_search = await db.execute(
            select(Chunks)
            .where(Chunks.job_id == job_id)
            .where(Chunks.chunk_tsv.op("@@")(
                func.websearch_to_tsquery("english", query)
            ))
            .order_by(
                func.ts_rank_cd(
                    Chunks.chunk_tsv,
                    func.websearch_to_tsquery("english", query)
                ).desc()
            )
            .limit(20)
        )
        keyword_search_results = keyword_search.scalars().all()
        fused_chunks = reciprocal_rank_fusion(
            [vector_search_results, keyword_search_results]
        )
        top_chunks = rerank(query, fused_chunks) if fused_chunks else []
    except SQLAlchemyError as exc:
        raise DatabaseError() from exc

    if not top_chunks:
        return {"answer": NO_EVIDENCE_ANSWER, "sources": []}

    try:
        return await generate_response(chunks=top_chunks, question=query)
    except (groq.APIError, RetryError) as exc:
        raise ProviderError() from exc
