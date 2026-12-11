"""Reusable synchronous client for Groq chat completions."""

from groq import (
    APIConnectionError,
    APIError,
    APIStatusError,
    AuthenticationError,
    Groq,
)

from .config import GroqSettings
from .exceptions import (
    GroqConnectionError,
    GroqRequestError,
    InvalidGroqApiKeyError,
)


class GroqClient:
    """Send single-turn prompts to the configured Groq model."""

    def __init__(
        self, settings: GroqSettings | None = None, sdk_client: Groq | None = None
    ):
        self._settings = settings
        self._client = sdk_client

    @property
    def settings(self) -> GroqSettings:
        """Load configuration on first use so graph construction stays safe."""
        if self._settings is None:
            self._settings = GroqSettings.from_env()
        return self._settings

    def generate_response(self, prompt: str) -> str:
        """Generate a response for a prompt, translating SDK errors to app errors."""
        if not prompt.strip():
            raise ValueError("Prompt must not be empty.")

        try:
            if self._client is None:
                self._client = Groq(api_key=self.settings.api_key)
            completion = self._client.chat.completions.create(
                model=self.settings.model,
                messages=[{"role": "user", "content": prompt}],
            )
        except AuthenticationError as exc:
            raise InvalidGroqApiKeyError(
                "Groq rejected the configured API key."
            ) from exc
        except APIConnectionError as exc:
            raise GroqConnectionError("Could not connect to the Groq API.") from exc
        except APIStatusError as exc:
            raise GroqRequestError(
                f"Groq request failed with HTTP status {exc.status_code}."
            ) from exc
        except APIError as exc:
            raise GroqRequestError("Groq request failed.") from exc

        if not completion.choices or not completion.choices[0].message.content:
            raise GroqRequestError("Groq returned an empty response.")

        return completion.choices[0].message.content
