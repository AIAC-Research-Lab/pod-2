"""Centralized exception hierarchy for the AI Travel Planner backend."""

from __future__ import annotations


class BackendError(Exception):
    """Base exception for all backend-specific errors."""


class ValidationError(BackendError, ValueError):
    """Raised when caller input fails domain or serialization validation."""


class TripNotFoundError(BackendError, LookupError):
    """Raised when an operation references a trip ID that does not exist."""


class DatabaseError(BackendError):
    """Raised when an unexpected SQLite database error occurs."""


class MigrationError(DatabaseError):
    """Raised when a schema migration cannot be applied safely."""
