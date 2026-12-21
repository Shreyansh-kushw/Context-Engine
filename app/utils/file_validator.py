from pathlib import Path

import aiofiles
import magic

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

    mime = magic.from_file(destination, mime=True)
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
