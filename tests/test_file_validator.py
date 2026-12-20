from pathlib import Path

import pytest

from app.utils.errors import (
    EmptyFileError,
    FileTooLargeError,
    MimeMismatchError,
    UnsupportedExtensionError,
)
from app.utils.file_validator import MAX_FILE_BYTES, validate_upload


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


class InterruptedUpload:
    async def read(self, size=-1):
        raise OSError("upload interrupted")


@pytest.mark.asyncio
async def test_empty_file(tmp_path: Path):
    with pytest.raises(EmptyFileError):
        await validate_upload(_MemoryUpload(b""), "empty.txt", tmp_path / "empty.txt")


@pytest.mark.asyncio
async def test_unsupported_extension(tmp_path: Path):
    with pytest.raises(UnsupportedExtensionError):
        await validate_upload(_MemoryUpload(b"hello"), "document.exe", tmp_path / "document.exe")


@pytest.mark.asyncio
async def test_spoofed_mime_extension(tmp_path: Path):
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    with pytest.raises(MimeMismatchError):
        await validate_upload(_MemoryUpload(png), "document.pdf", tmp_path / "document.pdf")


@pytest.mark.asyncio
async def test_file_size_exact_boundary(tmp_path: Path):
    written = await validate_upload(
        _MemoryUpload(b"A" * MAX_FILE_BYTES),
        "boundary.txt",
        tmp_path / "boundary.txt",
    )

    assert written == MAX_FILE_BYTES


@pytest.mark.asyncio
async def test_file_over_boundary(tmp_path: Path):
    with pytest.raises(FileTooLargeError):
        await validate_upload(
            _MemoryUpload(b"A" * (MAX_FILE_BYTES + 1)),
            "large.txt",
            tmp_path / "large.txt",
        )


@pytest.mark.asyncio
async def test_interrupted_upload(tmp_path: Path):
    destination = tmp_path / "interrupted.txt"

    with pytest.raises(OSError, match="upload interrupted"):
        await validate_upload(InterruptedUpload(), "interrupted.txt", destination)

    assert not destination.exists()
