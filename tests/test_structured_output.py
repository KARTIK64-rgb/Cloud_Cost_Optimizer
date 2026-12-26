import pytest

from cloud_optimizer.exceptions import LLMResponseError
from cloud_optimizer.structured_output import extract_json, generate_json
from tests.conftest import FakeLLMClient

SCHEMA = {
    "type": "object",
    "required": ["value"],
    "properties": {"value": {"type": "integer"}},
}


@pytest.mark.parametrize(
    "text",
    [
        '{"value": 1}',
        '```json\n{"value": 1}\n```',
        'Sure! Here is the JSON:\n{"value": 1}\nHope this helps.',
        '```\n{"value": 1}\n```',
    ],
)
def test_extract_json_tolerates_wrapping(text):
    assert extract_json(text) == {"value": 1}


def test_extract_json_handles_arrays_with_preamble():
    assert extract_json('Records: [{"a": 1}, {"a": 2}]') == [{"a": 1}, {"a": 2}]


def test_extract_json_rejects_garbage():
    with pytest.raises(ValueError):
        extract_json("I cannot help with that.")


def test_generate_json_returns_first_valid_response():
    client = FakeLLMClient([{"value": 7}])
    result = generate_json(client, task="t", system_prompt="s", user_prompt="u", schema=SCHEMA)
    assert result == {"value": 7}
    assert len(client.calls) == 1


def test_generate_json_retries_with_errors_in_prompt():
    client = FakeLLMClient(["not json at all", {"value": "seven"}, {"value": 7}])
    result = generate_json(
        client, task="t", system_prompt="s", user_prompt="u", schema=SCHEMA, max_retries=2
    )
    assert result == {"value": 7}
    assert len(client.calls) == 3
    retry_prompt = client.calls[2][-1]["content"]
    assert "rejected" in retry_prompt
    assert "value" in retry_prompt  # The schema error is quoted back to the model.


def test_generate_json_runs_business_validators():
    client = FakeLLMClient([{"value": -1}, {"value": 5}])
    positive = lambda data: [] if data["value"] > 0 else ["value must be positive"]  # noqa: E731
    result = generate_json(
        client, task="t", system_prompt="s", user_prompt="u", schema=SCHEMA, validators=[positive]
    )
    assert result == {"value": 5}
    assert "value must be positive" in client.calls[1][-1]["content"]


def test_generate_json_fails_clearly_after_last_attempt():
    client = FakeLLMClient(["nope", "still nope"])
    with pytest.raises(LLMResponseError) as excinfo:
        generate_json(
            client, task="widget", system_prompt="s", user_prompt="u", schema=SCHEMA, max_retries=1
        )
    error = excinfo.value
    assert error.attempts == 2
    assert error.raw_response == "still nope"
    assert "invalid widget" in str(error)
