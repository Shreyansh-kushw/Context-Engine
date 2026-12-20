import magic
from fastapi import HTTPException, status
from pathlib import Path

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
MAX_REQUEST_BYTES = 100 * 1024 * 1024 # 100MB
MAX_FILE_BYTES = 25 * 1024 * 1024  # 25MB
CHUNK_SIZE = 1024 * 1024  # 1 MB

async def validate_upload(file, filename: str, destination):
    total_bytes= 0
    destination = Path(destination).resolve()
    with open(destination, "wb") as output:
        while chunk := await file.read(CHUNK_SIZE):
            total_bytes += len(chunk)

            if total_bytes > MAX_FILE_BYTES:
                if destination.exists():
                    destination.unlink()

                raise HTTPException(
                    status_code=status.HTTP_413_PAYLOAD_TOO_LARGE,
                    detail=f"{filename} exceeds size limit",
                )

            output.write(chunk)

    mime = magic.from_file(destination, mime=True)
    if mime not in ALLOWED_MIME.values() or mime != ALLOWED_MIME.get(destination.suffix):
        if destination.exists():
                destination.unlink()
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"{filename}: unsupported type {mime}",
        )

    return total_bytes
