import json
import os
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch


class _APIConnectionError(Exception):
    pass


class _APIStatusError(Exception):
    def __init__(self, status_code):
        super().__init__("test-key must not appear")
        self.status_code = status_code


_groq_stub = ModuleType("groq")
_groq_stub.Groq = object
_groq_stub.APIConnectionError = _APIConnectionError
_groq_stub.APIStatusError = _APIStatusError
with patch.dict(sys.modules, {"groq": _groq_stub}):
    from splittrip import ai_service


def _completion(content, finish_reason="stop"):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason=finish_reason,
                message=SimpleNamespace(content=content),
            )
        ]
    )


def _valid_response():
    return json.dumps({
        "title": "Kyoto trip",
        "summary": "A few days exploring Kyoto.",
        "places": [{
            "name": "Fushimi Inari Taisha",
            "category": "culture",
            "description": "A shrine known for its hillside torii gates.",
            "estimated_cost_inr": 0,
            "duration_minutes": 90,
            "preference_score": 8,
            "quality_score": 9,
            "latitude": 34.9671,
            "longitude": 135.7727,
            "source_note": "Verify details locally.",
        }],
    })


class GeneratePlaceCandidatesTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {
            "AI_API_KEY": "test-key",
            "AI_MODEL": "test-model",
            "AI_TIMEOUT_SECONDS": "60",
        })
        environment.start()
        self.addCleanup(environment.stop)

    def _mock_client(self, *responses):
        create = Mock(side_effect=responses)
        client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        )
        factory = patch.object(ai_service, "Groq", return_value=client)
        factory.start()
        self.addCleanup(factory.stop)
        return create

    def _generate(self):
        return ai_service.generate_place_candidates(
            "Kyoto", 4, 12000, "history and quiet gardens"
        )

    def test_valid_json_returns_candidates_without_retry(self):
        create = self._mock_client(_completion(_valid_response()))

        result = self._generate()

        self.assertEqual(result["title"], "Kyoto trip")
        self.assertEqual(result["places"][0]["name"], "Fushimi Inari Taisha")
        self.assertEqual(create.call_count, 1)
        self.assertEqual(create.call_args.kwargs["model"], "test-model")
        self.assertEqual(create.call_args.kwargs["max_completion_tokens"], 8192)

    def test_malformed_json_retries_once_then_returns_invalid_response_error(self):
        create = self._mock_client(
            _completion('{"places": ['),
            _completion('{"places": ['),
        )

        with self.assertRaises(ai_service.AIResponseInvalidError) as raised:
            self._generate()

        self.assertIn("one compact retry", str(raised.exception))
        self.assertEqual(create.call_count, 2)
        self.assertIn("at most 8", create.call_args_list[1].kwargs["messages"][1]["content"])
        self.assertEqual(create.call_args_list[1].kwargs["max_completion_tokens"], 4096)

    def test_truncated_response_retries_before_parsing(self):
        create = self._mock_client(
            _completion('{"places": [', finish_reason="length"),
            _completion(_valid_response()),
        )
        with patch.object(ai_service, "_parse_candidates", wraps=ai_service._parse_candidates) as parse:
            result = self._generate()

        self.assertEqual(result["places"][0]["name"], "Fushimi Inari Taisha")
        self.assertEqual(create.call_count, 2)
        self.assertEqual(parse.call_count, 1)

    def test_repeated_truncation_returns_specific_error(self):
        create = self._mock_client(
            _completion('{"places": [', finish_reason="length"),
            _completion('{"places": [', finish_reason="length"),
        )

        with self.assertRaises(ai_service.AIResponseTruncatedError) as raised:
            self._generate()

        self.assertIn("remained truncated", str(raised.exception))
        self.assertEqual(create.call_count, 2)

    def test_invalid_place_fields_retry_and_can_succeed(self):
        invalid = json.dumps({"places": [{"name": 42, "estimated_cost_inr": "free"}]})
        create = self._mock_client(
            _completion(invalid),
            _completion(_valid_response()),
        )

        result = self._generate()

        self.assertEqual(result["places"][0]["name"], "Fushimi Inari Taisha")
        self.assertEqual(create.call_count, 2)

    def test_provider_exception_message_is_not_returned(self):
        create = self._mock_client(RuntimeError("test-key must not appear"))

        with self.assertRaises(ai_service.AIProviderError) as raised:
            self._generate()

        self.assertNotIn("test-key", str(raised.exception))
        self.assertIn("RuntimeError", str(raised.exception))
        self.assertEqual(create.call_count, 1)

    def test_provider_status_response_omits_error_body(self):
        create = self._mock_client(_APIStatusError(401))

        with self.assertRaises(ai_service.AIProviderError) as raised:
            self._generate()

        self.assertIn("HTTP 401", str(raised.exception))
        self.assertNotIn("test-key", str(raised.exception))
        self.assertEqual(create.call_count, 1)


if __name__ == "__main__":
    unittest.main()
