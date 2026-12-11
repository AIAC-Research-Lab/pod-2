"""Structured API errors shared by route and service layers."""

from __future__ import annotations


class ApiServiceError(RuntimeError):
    """Expected service failure that can be safely reported to an API client."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
