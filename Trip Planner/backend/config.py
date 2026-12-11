"""Centralized configuration and logging for the AI Travel Planner backend."""

from __future__ import annotations

import logging
import os
from pathlib import Path

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_RELATIVE_DB_PATH: Path = Path("data") / "travel_planner.db"
DEFAULT_DB_PATH: Path = PROJECT_ROOT / DEFAULT_RELATIVE_DB_PATH
DEFAULT_DB_TIMEOUT: float = 10.0
SCHEMA_VERSION: int = 3


def get_db_timeout() -> float:
    """Return the configured SQLite lock timeout in seconds."""
    raw = os.getenv("DB_TIMEOUT", "").strip()
    if not raw:
        return DEFAULT_DB_TIMEOUT
    try:
        value = float(raw)
        return value if value > 0 else DEFAULT_DB_TIMEOUT
    except ValueError:
        return DEFAULT_DB_TIMEOUT


def resolve_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve the SQLite database path relative to the project root.

    Args:
        db_path: Optional explicit path to the SQLite database. If omitted,
            uses the ``DB_PATH`` environment variable when set, or defaults to
            ``data/travel_planner.db`` under ``PROJECT_ROOT``.

    Returns:
        An absolute ``Path`` to the SQLite database file.
    """
    raw_path: Path | str | None = db_path
    if raw_path is None:
        env_path = os.getenv("DB_PATH", "").strip()
        raw_path = env_path if env_path else DEFAULT_RELATIVE_DB_PATH

    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    return candidate.resolve()


def get_backend_logger(name: str = "backend") -> logging.Logger:
    """Return a configured standard-library logger for backend modules."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
