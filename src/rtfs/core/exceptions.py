from __future__ import annotations


class RTFSError(Exception):
    """Base exception for all RTFS SDK errors."""


class ProviderError(RTFSError):
    """Raised when one or more screenplay providers fail."""

    def __init__(self, message: str, *, provider: str | None = None) -> None:
        super().__init__(message)
        self.provider = provider


class NetworkError(RTFSError):
    """Raised on HTTP/network transport or SSRF validation failures."""


class ScriptNotFoundError(RTFSError, LookupError):
    """Raised when a requested screenplay cannot be found."""


class ParseError(RTFSError, ValueError):
    """Raised when a screenplay payload cannot be parsed."""


class UnsupportedFormatError(ParseError):
    """Raised when a file extension or content_type is not supported."""


class ResourceLimitError(RTFSError, ValueError):
    """Raised when a size, page, concurrency, or time budget is exceeded."""


class CacheError(RTFSError):
    """Raised when a cache backend operation fails."""
