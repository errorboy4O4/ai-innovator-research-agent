"""Tests for the LLM client: what is retried, and what the user sees when it fails."""

from types import SimpleNamespace

import pytest
from google.genai import errors

from research_agent import llm


def _reply(text, finish="STOP"):
    return SimpleNamespace(
        text=text,
        candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name=finish))],
        prompt_feedback=None,
    )


def _api_error(code, message="boom"):
    return errors.APIError(code, {"error": {"code": code, "message": message, "status": "X"}})


@pytest.fixture
def fake(monkeypatch):
    """Serve scripted replies (or raise scripted errors) instead of calling the API."""
    state = SimpleNamespace(script=[], calls=0, sleeps=[])

    def generate_content(**_kwargs):
        item = state.script[min(state.calls, len(state.script) - 1)]
        state.calls += 1
        if isinstance(item, Exception):
            raise item
        return item

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr(llm, "_get_client", lambda: client)
    monkeypatch.setattr(llm.time, "sleep", state.sleeps.append)
    return state


@pytest.mark.parametrize("code", [429, 500, 502, 503, 504])
def test_temporary_api_errors_are_retried(fake, code):
    fake.script = [_api_error(code), _reply("ok")]
    assert llm.call_llm("s", "u") == "ok"
    assert fake.calls == 2


def test_connection_errors_are_retried(fake):
    import httpx2

    fake.script = [httpx2.ConnectError("no route"), httpx2.ReadTimeout("slow"), _reply("ok")]
    assert llm.call_llm("s", "u") == "ok"


@pytest.mark.parametrize("code", [400, 403, 404])
def test_permanent_errors_are_not_retried(fake, code):
    # "generateContent" contains "rate", which used to look like a rate limit.
    fake.script = [_api_error(code, "model is not supported for generateContent")]
    with pytest.raises(RuntimeError):
        llm.call_llm("s", "u")
    assert fake.calls == 1
    assert fake.sleeps == []


def test_no_sleep_after_the_last_attempt(fake):
    fake.script = [_api_error(503)]
    with pytest.raises(RuntimeError):
        llm.call_llm("s", "u")
    assert fake.calls == llm.MAX_RETRIES
    assert len(fake.sleeps) == llm.MAX_RETRIES - 1


@pytest.mark.parametrize(
    "reply", [_reply(None, "SAFETY"), _reply(""), _reply("half", "MAX_TOKENS")]
)
def test_blocked_empty_or_truncated_reply_is_a_clear_error(fake, reply):
    fake.script = [reply]
    with pytest.raises(RuntimeError):
        llm.call_llm("s", "u")


def test_malformed_json_is_retried_then_reported(fake):
    fake.script = [_reply("{not json"), _reply('{"a": 1}')]
    assert llm.call_llm_json("s", "u") == {"a": 1}
    fake.script, fake.calls = [_reply("{not json")], 0
    with pytest.raises(RuntimeError):
        llm.call_llm_json("s", "u")


def _rate_limit(delay):
    retry_info = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}
    return errors.APIError(429, {"error": {"code": 429, "message": "x", "details": [retry_info]}})


def test_waits_as_long_as_the_api_asks(fake):
    fake.script = [_rate_limit("41s"), _reply("ok")]
    assert llm.call_llm("s", "u") == "ok"
    assert fake.sleeps[0] >= 41


@pytest.mark.parametrize("delay", ["soon", None, "", 7])
def test_an_unreadable_retry_delay_falls_back_to_backoff(fake, delay):
    fake.script = [_rate_limit(delay), _reply("ok")]
    assert llm.call_llm("s", "u") == "ok"
    assert fake.sleeps == [llm.BASE_DELAY]


def test_a_very_long_requested_wait_fails_at_once(fake):
    # A used-up daily quota asks for hours. Waiting would only look like a hang.
    fake.script = [_rate_limit("20000s")]
    with pytest.raises(llm.LLMError, match="quota"):
        llm.call_llm("s", "u")
    assert fake.calls == 1


def test_half_an_emoji_in_a_reply_does_not_break_saving(fake):
    fake.script = [_reply('{"reason": "rose \\ud83d sharply \\ud83d\\ude00"}')]
    reply = llm.call_llm_json("s", "u")
    assert reply == {"reason": "rose ? sharply \U0001f600"}


def test_half_an_emoji_in_a_text_reply_can_be_saved(fake):
    """It is valid in a JSON response but cannot be written as UTF-8, so the brief was lost."""
    fake.script = [_reply("# Brief \ud83d end")]
    assert llm.call_llm("system", "payload").encode("utf-8") == b"# Brief ? end"
