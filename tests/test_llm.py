import json
from pathlib import Path
from unittest.mock import patch

import requests

from detective.llm import call_llm

FIXTURE = Path(__file__).parent / "fixtures" / "llm_response_r3_example.json"


class _FakeResponse:
    def __init__(self, content: str):
        self._content = content

    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"content": self._content}}


def test_recorded_response_parses_into_llm_output():
    recorded = FIXTURE.read_text()
    with patch("detective.llm.requests.post", return_value=_FakeResponse(recorded)):
        result = call_llm("system", "user")
    assert result.error is None
    assert result.attempts == 1
    assert result.output.issues[0].citation.reference == "R3"


def test_invalid_json_triggers_retry_then_succeeds():
    good = FIXTURE.read_text()
    responses = [_FakeResponse("not json"), _FakeResponse(good)]
    with patch("detective.llm.requests.post", side_effect=responses):
        result = call_llm("system", "user")
    assert result.attempts == 2
    assert result.error is None
    assert result.output.issues[0].citation.reference == "R3"


def test_two_invalid_responses_return_schema_invalid_error():
    responses = [_FakeResponse("not json"), _FakeResponse("still not json")]
    with patch("detective.llm.requests.post", side_effect=responses):
        result = call_llm("system", "user")
    assert result.output is None
    assert result.error["code"] == "SCHEMA_INVALID"


def test_connection_error_without_hosted_backend_returns_model_unavailable():
    with patch("detective.llm.requests.post", side_effect=requests.ConnectionError("refused")):
        result = call_llm("system", "user")
    assert result.output is None
    assert result.error["code"] == "MODEL_UNAVAILABLE"
    assert result.backend == "local"
