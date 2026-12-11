"""Application-level errors raised by the Groq integration."""


class GroqClientError(RuntimeError):
    """Base error for Groq configuration and request failures."""


class MissingGroqApiKeyError(GroqClientError):
    """Raised when no Groq API key is configured."""


class InvalidGroqApiKeyError(GroqClientError):
    """Raised when Groq rejects the configured API key."""


class GroqConnectionError(GroqClientError):
    """Raised when the Groq API cannot be reached."""


class GroqRequestError(GroqClientError):
    """Raised when Groq rejects or cannot process a request."""


class AgentResponseError(RuntimeError):
    """Raised when a model response is not valid for the workflow schema."""
