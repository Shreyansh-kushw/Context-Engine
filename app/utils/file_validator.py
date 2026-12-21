import codecs
from pathlib import Path

import aiofiles

from app.utils.config import settings
from app.utils.errors import (
    BatchTooLargeError,
    EmptyFileError,
    FileTooLargeError,
    MimeMismatchError,
    TooManyFilesError,
    UnsupportedExtensionError,
    UnsupportedMimeError,
)

ALLOWED_MIME = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".webp": "image/webp",
    ".tiff": "image/tiff",
    ".tif": "image/tiff",
}
MAX_REQUEST_BYTES = settings.max_request_bytes
MAX_FILE_BYTES = settings.max_file_bytes
CHUNK_SIZE = 1024 * 1024  # 1 MB
_NON_TEXT_BYTES = bytes(range(9)) + b"\x0b" + bytes(range(14, 32)) + b"\x7f"


def _is_text_file(path: Path) -> bool:
    decoder = codecs.getincrementaldecoder("utf-8")()

    try:
        with path.open("rb") as source:
            while chunk := source.read(CHUNK_SIZE):
                if len(chunk.translate(None, _NON_TEXT_BYTES)) != len(chunk):
                    return False
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False

    return True


def _detect_mime(path: Path) -> str:
    with path.open("rb") as source:
        header = source.read(1024)

    if b"%PDF-" in header:
        return "application/pdf"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if header.startswith(b"BM"):
        return "image/bmp"
    if header.startswith((b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")):
        return "image/tiff"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    if _is_text_file(path):
        return "text/plain"
    return "application/octet-stream"


def validate_file_count(files: list) -> None:
    if len(files) > settings.max_file_count:
        raise TooManyFilesError(settings.max_file_count)


def validate_batch_size(total_bytes: int) -> None:
    if total_bytes > MAX_REQUEST_BYTES:
        raise BatchTooLargeError(MAX_REQUEST_BYTES)


async def validate_upload(file, filename: str, destination):
    total_bytes = 0
    destination = Path(destination).resolve()

    try:
        async with aiofiles.open(destination, "wb") as output:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break

                total_bytes += len(chunk)

                if total_bytes > MAX_FILE_BYTES:
                    raise FileTooLargeError(filename, MAX_FILE_BYTES)

                await output.write(chunk)
    except Exception:
        if destination.exists():
            destination.unlink()
        raise

    if total_bytes == 0:
        if destination.exists():
            destination.unlink()
        raise EmptyFileError(filename)

    suffix = destination.suffix.lower()
    if suffix not in ALLOWED_MIME:
        if destination.exists():
            destination.unlink()
        raise UnsupportedExtensionError(filename)

    mime = _detect_mime(destination)
    expected_mime = ALLOWED_MIME[suffix]
    if mime not in ALLOWED_MIME.values():
        if destination.exists():
            destination.unlink()
        raise UnsupportedMimeError(filename, mime)
    if mime != expected_mime:
        if destination.exists():
            destination.unlink()
        raise MimeMismatchError(filename, suffix, mime)

    return total_bytes
