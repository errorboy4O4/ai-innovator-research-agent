"""Thin LLM client. The only module that talks to the Gemini API."""

from __future__ import annotations

import json
import logging
import os
import re
import time

logger = logging.getLogger(__name__)

_client = None

MAX_RETRIES = 6
MAX_JSON_RETRIES = 2
BASE_DELAY = 2.0
TIMEOUT_MS = 180_000
# A per-minute limit clears within a minute. A longer wait means a used-up daily quota.
MAX_WAIT = 120.0

# Timeout, rate limit, and temporary server errors.
_RETRYABLE_CODES = {408, 429, 500, 502, 503, 504}
_CONNECTION_ERRORS = {"TransportError", "TimeoutError", "ConnectionError"}

LIST_MODELS_COMMAND = (
    'python -c "from dotenv import load_dotenv; load_dotenv(); from google import genai; '
    '[print(m.name) for m in genai.Client().models.list()]"'
)


class LLMError(RuntimeError):
    """The model could not be called, or gave no usable reply. The message is for the user."""


def _is_retryable(e: Exception) -> bool:
    """Decide from the status code or error type, never from words in the message."""
    code = getattr(e, "code", None)
    if isinstance(code, int):
        return code in _RETRYABLE_CODES
    return any(cls.__name__ in _CONNECTION_ERRORS for cls in type(e).__mro__)


def _requested_delay(e: Exception) -> float:
    """Seconds the API asked us to wait, or 0 if it did not say."""
    body = getattr(e, "details", None)
    error = body.get("error", body) if isinstance(body, dict) else {}
    details = error.get("details") if isinstance(error, dict) else None
    for item in details if isinstance(details, list) else []:
        value = item.get("retryDelay") if isinstance(item, dict) else None
        if isinstance(value, str) and (m := re.fullmatch(r"(\d+(?:\.\d+)?)s", value)):
            return float(m.group(1))
    return 0.0


def _get_client():
    global _client
    if _client is not None:
        return _client

    from dotenv import load_dotenv

    load_dotenv()
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise LLMError("GEMINI_API_KEY not set. Copy .env.example to .env and add your key.")

    from google import genai
    from google.genai import types

    _client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=TIMEOUT_MS))
    return _client


def get_model_name() -> str:
    return os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"


def _explain(e: Exception, model: str) -> str:
    """A message that tells the user what to do about a permanent API error."""
    code = getattr(e, "code", None)
    if code == 404:
        advice = (
            f"Model '{model}' was not found or is not accessible (404). Set GEMINI_MODEL in "
            f".env to a model your Google AI Studio account can use. To list them:\n"
            f"  {LIST_MODELS_COMMAND}"
        )
    elif code in (401, 403) or "api key" in str(e).lower():
        advice = "The Gemini API rejected the key. Check GEMINI_API_KEY in .env."
    else:
        advice = f"The call to model '{model}' failed."
    return f"{advice}\nOriginal API error: {e}"


def _reply_text(response) -> str:
    """The reply's text, or an error if it was blocked, empty or cut short."""
    candidates = getattr(response, "candidates", None) or []
    reason = getattr(candidates[0], "finish_reason", None) if candidates else None
    finish = getattr(reason, "name", None) or "unknown"
    if finish == "MAX_TOKENS":
        raise LLMError("The model's reply was cut off at its length limit.")
    text = getattr(response, "text", None)
    if not text or not text.strip():
        feedback = getattr(response, "prompt_feedback", None)
        blocked = getattr(feedback, "block_reason", None)
        detail = f"prompt blocked: {blocked}" if blocked else f"finish reason: {finish}"
        raise LLMError(f"The model returned no text ({detail}).")
    # Half of an emoji is valid in a JSON response but cannot be saved as UTF-8.
    return text.encode("utf-8", "replace").decode("utf-8")


def _generate(system_prompt: str, user_payload: str, temperature: float, as_json: bool) -> str:
    """One model reply, retrying temporary failures with increasing delays."""
    from google.genai import types

    client = _get_client()
    model = get_model_name()
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=temperature,
        response_mime_type="application/json" if as_json else None,
    )

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = client.models.generate_content(
                model=model, contents=user_payload, config=config
            )
        except Exception as e:
            if not _is_retryable(e):
                raise LLMError(_explain(e, model)) from e
            requested = _requested_delay(e)
            if attempt == MAX_RETRIES or requested > MAX_WAIT:
                raise LLMError(
                    f"The Gemini API was still unavailable or rate limited after {attempt} "
                    f"attempt(s). Try again later, or check your quota.\nLast error: {e}"
                ) from e
            # One second more than asked, so the retry does not land on the boundary.
            delay = BASE_DELAY * 2 ** (attempt - 1)
            if requested:
                delay = max(delay, requested + 1)
            logger.warning(
                "Temporary API error (attempt %d/%d), retrying in %.0fs: %s",
                attempt,
                MAX_RETRIES,
                delay,
                str(e)[:120],
            )
            time.sleep(delay)
        else:
            return _reply_text(response)
    raise AssertionError("unreachable")


def call_llm(system_prompt: str, user_payload: str, temperature: float = 0.2) -> str:
    """Call the LLM and return the text response."""
    return _generate(system_prompt, user_payload, temperature, as_json=False)


def call_llm_json(system_prompt: str, user_payload: str, temperature: float = 0.1) -> dict | list:
    """Call the LLM requesting JSON output, return parsed JSON. Malformed JSON is re-asked."""
    for attempt in range(MAX_JSON_RETRIES + 1):
        text = _generate(system_prompt, user_payload, temperature, as_json=True)
        try:
            data = json.loads(text)
            # Half of an emoji is valid JSON but cannot be saved as UTF-8.
            return json.loads(json.dumps(data, ensure_ascii=False).encode("utf-8", "replace"))
        except json.JSONDecodeError as e:
            error = e
            logger.warning("Reply was not valid JSON (attempt %d): %s", attempt + 1, e)
    raise LLMError(f"The model did not return valid JSON after {attempt + 1} attempts: {error}")
