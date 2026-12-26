"""Domain errors that the API layer turns into problem responses."""

from typing import Any


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message_de: str, *, code: str | None = None, details: Any = None) -> None:
        super().__init__(message_de)
        self.message_de = message_de
        self.details = details
        if code:
            self.code = code


class NotFoundError(AppError):
    """Also used when the caller may not see the object, so its existence is not revealed."""

    status_code = 404
    code = "not_found"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "payload_too_large"


class UnsupportedFileError(AppError):
    status_code = 415
    code = "unsupported_file"


class ValidationFailedError(AppError):
    status_code = 422
    code = "validation_failed"


class TooManyRequestsError(AppError):
    status_code = 429
    code = "too_many_requests"


class UpstreamError(AppError):
    status_code = 502
    code = "upstream_error"
