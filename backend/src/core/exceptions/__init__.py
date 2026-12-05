"""The errors services raise. Never HTTPException: the HTTP layer is the routes' business.

Each one becomes `{"detail": "..."}` with its status code (handlers.py), the same
shape FastAPI uses, which is what the web and desktop apps read.
"""


class AppException(Exception):
    status_code = 500

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class BadRequestException(AppException):
    status_code = 400


class UnauthenticatedException(AppException):
    """No session, or one that is no longer valid."""

    status_code = 401


class UnauthorizedException(AppException):
    """Logged in (or not), but not allowed to do this."""

    status_code = 403


class NotFoundException(AppException):
    status_code = 404


class ConflictException(AppException):
    status_code = 409


class UnsupportedMediaTypeException(AppException):
    status_code = 415


class NotConfiguredException(AppException):
    """The server is not set up for this (a missing API key, the wrong OS)."""

    status_code = 501


class UpstreamException(AppException):
    """A service we depend on (the model provider) refused or failed."""

    status_code = 502
