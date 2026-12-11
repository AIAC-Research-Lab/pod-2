"""Tests for Groq configuration and client behavior."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ai_agent.config import DEFAULT_GROQ_MODEL, GroqSettings
from ai_agent.exceptions import (
    GroqConnectionError,
    GroqRequestError,
    InvalidGroqApiKeyError,
    MissingGroqApiKeyError,
)
from ai_agent.groq_client import GroqClient
from ai_agent.workflow import build_travel_planner_graph


class GroqSettingsTests(unittest.TestCase):
    def test_api_key_is_required(self) -> None:
        with patch("ai_agent.config.load_dotenv"), patch.dict(
            os.environ, {"GROQ_API_KEY": ""}, clear=True
        ):
            with self.assertRaises(MissingGroqApiKeyError):
                GroqSettings.from_env()

    def test_model_can_be_configured_and_key_is_not_in_repr(self) -> None:
        with patch("ai_agent.config.load_dotenv"), patch.dict(
            os.environ,
            {"GROQ_API_KEY": "test-key", "GROQ_MODEL": "test-model"},
            clear=True,
        ):
            settings = GroqSettings.from_env()

        self.assertEqual(settings.model, "test-model")
        self.assertNotIn("test-key", repr(settings))

    def test_default_model_is_used_when_model_is_unset(self) -> None:
        with patch("ai_agent.config.load_dotenv"), patch.dict(
            os.environ, {"GROQ_API_KEY": "test-key"}, clear=True
        ):
            settings = GroqSettings.from_env()

        self.assertEqual(settings.model, DEFAULT_GROQ_MODEL)

    def test_missing_key_returns_workflow_error_instead_of_graph_build_error(
        self,
    ) -> None:
        with patch("ai_agent.config.load_dotenv"), patch.dict(
            os.environ, {"GROQ_API_KEY": ""}, clear=True
        ):
            graph = build_travel_planner_graph()
            result = graph.invoke({"user_request": "Plan a trip to Portland."})

        self.assertEqual(result["status"], "error")
        self.assertIn("GROQ_API_KEY is missing", result["error"])
        self.assertIsNone(result["itinerary"])


class GroqClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = GroqSettings(api_key="test-key", model="test-model")
        self.sdk_client = Mock()
        self.client = GroqClient(settings=self.settings, sdk_client=self.sdk_client)

    def test_generate_response_uses_configured_model(self) -> None:
        self.sdk_client.chat.completions.create.return_value = SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content="A test response."))
            ]
        )

        response = self.client.generate_response("Plan a short trip.")

        self.assertEqual(response, "A test response.")
        self.sdk_client.chat.completions.create.assert_called_once_with(
            model="test-model",
            messages=[{"role": "user", "content": "Plan a short trip."}],
        )

    def test_empty_prompt_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.client.generate_response("  ")

        self.sdk_client.chat.completions.create.assert_not_called()

    def test_authentication_error_is_translated_without_revealing_key(self) -> None:
        class FakeAuthenticationError(Exception):
            pass

        self.sdk_client.chat.completions.create.side_effect = FakeAuthenticationError(
            "test-key"
        )
        with patch(
            "ai_agent.groq_client.AuthenticationError", FakeAuthenticationError
        ):
            with self.assertRaises(InvalidGroqApiKeyError) as raised:
                self.client.generate_response("Hello")

        self.assertNotIn("test-key", str(raised.exception))

    def test_connection_error_is_translated(self) -> None:
        class FakeConnectionError(Exception):
            pass

        self.sdk_client.chat.completions.create.side_effect = FakeConnectionError(
            "connection unavailable"
        )
        with patch("ai_agent.groq_client.APIConnectionError", FakeConnectionError):
            with self.assertRaises(GroqConnectionError):
                self.client.generate_response("Hello")

    def test_request_error_is_translated(self) -> None:
        class FakeStatusError(Exception):
            status_code = 429

        self.sdk_client.chat.completions.create.side_effect = FakeStatusError(
            "request failed"
        )
        with patch("ai_agent.groq_client.APIStatusError", FakeStatusError):
            with self.assertRaisesRegex(GroqRequestError, "429"):
                self.client.generate_response("Hello")


class GroqConnectivityTests(unittest.TestCase):
    def test_live_connectivity(self) -> None:
        if os.getenv("GROQ_RUN_LIVE_TEST") != "1":
            self.skipTest("Set GROQ_RUN_LIVE_TEST=1 to make a real Groq API request.")

        response = GroqClient().generate_response("Reply with the word OK.")
        self.assertTrue(response.strip())


if __name__ == "__main__":
    unittest.main()
