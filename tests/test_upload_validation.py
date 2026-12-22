from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.services import pipelines
from app.services.pipelines import image_and_text_pipeline, pdf_pipeline
from app.utils.errors import (
    BatchTooLargeError,
    CorruptedImageError,
    ImageTooLargeError,
    MalformedPdfError,
    MimeMismatchError,
    TooManyFilesError,
)
from app.utils.file_validator import (
    MAX_REQUEST_BYTES,
    validate_batch_size,
    validate_file_count,
    validate_upload,
)


class _MemoryUpload:
    def __init__(self, data: bytes):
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


def test_too_many_files():
    with pytest.raises(TooManyFilesError):
        validate_file_count([object()] * 11)


def test_batch_exact_boundary():
    validate_batch_size(MAX_REQUEST_BYTES)


def test_batch_over_boundary():
    with pytest.raises(BatchTooLargeError):
        validate_batch_size(MAX_REQUEST_BYTES + 1)


@pytest.mark.asyncio
async def test_mixed_valid_and_invalid_batch(tmp_path: Path):
    valid_destination = tmp_path / "valid.txt"
    invalid_destination = tmp_path / "invalid.pdf"

    await validate_upload(
        _MemoryUpload(b"Valid text"),
        "valid.txt",
        valid_destination,
    )

    with pytest.raises(MimeMismatchError):
        await validate_upload(
            _MemoryUpload(b"not a pdf"),
            "invalid.pdf",
            invalid_destination,
        )

    assert valid_destination.exists()
    assert not invalid_destination.exists()


def test_malformed_pdf(tmp_path: Path):
    malformed = tmp_path / "broken.pdf"
    malformed.write_bytes(b"not a pdf")

    with pytest.raises(MalformedPdfError):
        pdf_pipeline(malformed, "broken.pdf")


def test_oversized_image(tmp_path: Path):
    oversized = tmp_path / "oversized.png"
    from app.utils.config import settings

    Image.new("RGB", (settings.max_image_width + 1, 1)).save(oversized)

    with pytest.raises(ImageTooLargeError):
        image_and_text_pipeline(oversized)


def test_malformed_image(tmp_path: Path):
    malformed = tmp_path / "broken.png"
    malformed.write_bytes(b"not an image")

    with pytest.raises(CorruptedImageError):
        image_and_text_pipeline(malformed)


@pytest.mark.parametrize(
    ("file_type", "page_count", "markdown"),
    [
        ("pdf", 1, "x" * 11),
        ("pdf", 11, "x" * 6),
        ("txt", None, "x" * 11),
    ],
)
def test_extracted_text_error_reports_configured_limit(
    tmp_path: Path, monkeypatch, file_type, page_count, markdown
):
    monkeypatch.setattr(pipelines.settings, "max_extracted_text_bytes", 10)

    class FakePdf:
        needs_pass = False

        def __init__(self):
            self.metadata = {}
            self.page_count = page_count

        def __getitem__(self, index):
            return object()

        def close(self):
            pass

    result_document = SimpleNamespace(export_to_markdown=lambda: markdown)
    converter = SimpleNamespace(
        convert=lambda *args, **kwargs: SimpleNamespace(document=result_document)
    )
    monkeypatch.setattr(pipelines, "DocumentConverter", lambda **kwargs: converter)
    monkeypatch.setattr(pipelines, "generate_chunks", lambda **kwargs: [])

    if file_type == "pdf":
        monkeypatch.setattr(pipelines.fitz, "open", lambda _: FakePdf())
        monkeypatch.setattr(
            pipelines,
            "PdfPipelineOptions",
            lambda: SimpleNamespace(do_ocr=False, ocr_options=None),
        )
        monkeypatch.setattr(pipelines, "EasyOcrOptions", lambda: object())
        monkeypatch.setattr(pipelines, "PdfFormatOption", lambda **kwargs: object())
        filepath = tmp_path / "document.pdf"
        process = lambda: pdf_pipeline(filepath, filepath.name)
    else:
        filepath = tmp_path / "document.txt"
        filepath.write_text("content")
        process = lambda: image_and_text_pipeline(filepath)

    with pytest.raises(pipelines.FileContentTooLargeError) as error:
        process()

    assert error.value.detail["message"].endswith("10 byte limit.")
