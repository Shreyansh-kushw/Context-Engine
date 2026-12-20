from fastapi import HTTPException, status


class APIError(HTTPException):
    def __init__(self, status_code: int, code: str, message: str, filename: str | None = None):
        detail = {"code": code, "message": message}
        if filename:
            detail["filename"] = filename
        super().__init__(status_code=status_code, detail=detail)


class EmptyUploadError(APIError):
    def __init__(self):
        super().__init__(status.HTTP_400_BAD_REQUEST, "EMPTY_UPLOAD", "No file was uploaded.")


class TooManyFilesError(APIError):
    def __init__(self, maximum: int):
        super().__init__(status.HTTP_413_CONTENT_TOO_LARGE, "TOO_MANY_FILES", f"Maximum {maximum} files are allowed per request.")


class EmptyFileError(APIError):
    def __init__(self, filename: str):
        super().__init__(status.HTTP_400_BAD_REQUEST, "EMPTY_FILE", "The uploaded file is empty.", filename)


class FileTooLargeError(APIError):
    def __init__(self, filename: str, maximum_bytes: int):
        super().__init__(status.HTTP_413_CONTENT_TOO_LARGE, "FILE_TOO_LARGE", f"File exceeds the {maximum_bytes} byte limit.", filename)


class FileContentTooLargeError(APIError):
    def __init__(self, filename: str, maximum_bytes: int):
        super().__init__(status.HTTP_413_CONTENT_TOO_LARGE, "FILE_CONTENT_TOO_LARGE", f"File content exceeds the {maximum_bytes} byte limit.", filename)


class RequestTooLargeError(APIError):
    def __init__(self, maximum_bytes: int):
        super().__init__(status.HTTP_413_CONTENT_TOO_LARGE, "REQUEST_TOO_LARGE", f"Request exceeds the {maximum_bytes} byte limit.")


class BatchTooLargeError(APIError):
    def __init__(self, maximum_bytes: int):
        super().__init__(status.HTTP_413_CONTENT_TOO_LARGE, "BATCH_TOO_LARGE", f"Batch exceeds the {maximum_bytes} byte limit.")


class UnsupportedExtensionError(APIError):
    def __init__(self, filename: str):
        super().__init__(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_EXTENSION", "The file extension is not supported.", filename)


class UnsupportedMimeError(APIError):
    def __init__(self, filename: str, mime: str):
        super().__init__(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_MIME", f"The detected MIME type '{mime}' is not supported.", filename)


class MimeMismatchError(APIError):
    def __init__(self, filename: str, extension: str, mime: str):
        super().__init__(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "MIME_MISMATCH", f"Extension '{extension}' does not match detected MIME type '{mime}'.", filename)


class MalformedPdfError(APIError):
    def __init__(self, filename: str):
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, "MALFORMED_PDF", "The PDF is corrupted or invalid.", filename)


class EmptyPdfError(APIError):
    def __init__(self, filename: str):
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, "EMPTY_PDF", "The PDF contains no pages.", filename)


class PasswordProtectedPdfError(APIError):
    def __init__(self, filename: str):
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, "PASSWORD_PROTECTED_PDF", "Password-protected PDFs are not supported.", filename)


class EncryptedPdfError(APIError):
    def __init__(self, filename: str):
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, "ENCRYPTED_PDF", "Encrypted PDFs are not supported.", filename)


class TooManyPdfPagesError(APIError):
    def __init__(self, filename: str, page_count: int, maximum: int):
        super().__init__(status.HTTP_413_CONTENT_TOO_LARGE, "TOO_MANY_PDF_PAGES", f"PDF has {page_count} pages; maximum is {maximum}.", filename)


class CorruptedImageError(APIError):
    def __init__(self, filename: str):
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, "CORRUPTED_IMAGE", "The image is corrupted or invalid.", filename)


class ImageTooLargeError(APIError):
    def __init__(self, filename: str, width: int, height: int, max_width: int, max_height: int):
        super().__init__(status.HTTP_413_CONTENT_TOO_LARGE, "IMAGE_TOO_LARGE", f"Image dimensions {width}x{height} exceed maximum {max_width}x{max_height}.", filename)


class UnsupportedFileTypeError(APIError):
    def __init__(self, filename: str):
        super().__init__(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_FILE_TYPE", "The parser does not support this file type.", filename)


class InvalidApiKeyError(APIError):
    def __init__(self):
        super().__init__(status.HTTP_401_UNAUTHORIZED, "INVALID_API_KEY", "Invalid API key.")


class JobNotFoundError(APIError):
    def __init__(self):
        super().__init__(status.HTTP_403_FORBIDDEN, "JOB_NOT_FOUND_OR_FORBIDDEN", "Job was not found or is not owned by this identity.")


class JobNotFoundByIdError(APIError):
    def __init__(self):
        super().__init__(status.HTTP_404_NOT_FOUND, "JOB_NOT_FOUND", "Job ID was not found.")


class JobFailedError(APIError):
    def __init__(self, detail: str):
        super().__init__(status.HTTP_409_CONFLICT, "JOB_FAILED", detail)


class JobProcessingError(APIError):
    def __init__(self):
        super().__init__(status.HTTP_409_CONFLICT, "JOB_PROCESSING", "The document job is still processing.")


class DatabaseError(APIError):
    def __init__(self):
        super().__init__(status.HTTP_500_INTERNAL_SERVER_ERROR, "DATABASE_ERROR", "A database operation failed.")


class InternalServerError(APIError):
    def __init__(self, detail: str = "An internal server error occurred."):
        super().__init__(status.HTTP_500_INTERNAL_SERVER_ERROR, "INTERNAL_SERVER_ERROR", detail)


class ProviderError(APIError):
    def __init__(self):
        super().__init__(status.HTTP_502_BAD_GATEWAY, "PROVIDER_ERROR", "The language model provider is temporarily unavailable. Please try again later.")
