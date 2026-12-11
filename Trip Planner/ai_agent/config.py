"""Environment-based configuration for the Groq client."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from .exceptions import MissingGroqApiKeyError

DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class GroqSettings:
    """Groq connection settings loaded from environment variables."""

    api_key: str = field(repr=False)
    model: str = DEFAULT_GROQ_MODEL

    @classmethod
    def from_env(cls) -> "GroqSettings":
        """Load settings from the process environment and the project .env file."""
        load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

        api_key = os.getenv("GROQ_API_KEY", "").strip()
        if not api_key:
            raise MissingGroqApiKeyError(
                "GROQ_API_KEY is missing. Set it in your environment or local .env file."
            )

        model = os.getenv("GROQ_MODEL", "").strip() or DEFAULT_GROQ_MODEL
        return cls(api_key=api_key, model=model)
