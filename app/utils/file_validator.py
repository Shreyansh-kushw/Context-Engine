import magic
from fastapi import HTTPException, status

ALLOWED_MIME = {
    "application/pdf",
    "text/plain",
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/bmp",
    "image/webp",
    "image/tiff",
}
MAX_FILE_BYTES = 25 * 1024 * 1024  # 25MB
CHUNK_SIZE = 1024 * 1024  # 1 MB

async def validate_upload(file, filename: str, destination):
    total_bytes= 0

    with open(destination, "wb") as output:
        while chunk := await file.read(CHUNK_SIZE):
            total_bytes += len(chunk)

            if total_bytes > MAX_FILE_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_PAYLOAD_TOO_LARGE,
                    detail=f"{filename} exceeds size limit",
                )

            output.write(chunk)

    mime = magic.from_buffer(content, mime=True)
    if mime not in ALLOWED_MIME:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"{filename}: unsupported type {mime}",
        )
