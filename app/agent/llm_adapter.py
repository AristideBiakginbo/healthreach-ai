"""Optional provider-independent LLM adapter with safe deterministic fallback."""

from __future__ import annotations

import json
import logging
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.config import get_settings

logger = logging.getLogger(__name__)

_NUMERIC_TOKEN_RE = re.compile(r"(?<![\w])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?![\w])")


def _numeric_tokens(text: object) -> set[str]:
    if not isinstance(text, str):
        return set()
    return {match.group(0) for match in _NUMERIC_TOKEN_RE.finditer(text)}


def llm_is_configured() -> bool:
    """Return True only when server-side LLM URL, API key, and model are configured."""

    settings = get_settings()
    return bool(
        settings.agent_llm_base_url
        and settings.agent_llm_api_key
        and settings.agent_llm_model
    )


def synthesize_with_optional_llm(
    *,
    user_question: str,
    deterministic_summary: str,
    evidence_json: str,
) -> tuple[str | None, str | None]:
    """Optionally polish/synthesize already-verified deterministic evidence via LLM.

    Never sends credentials to the client and never allows the LLM to invent numbers.
    Returns (llm_answer, fallback_reason).
    """

    if not llm_is_configured():
        return None, None

    settings = get_settings()
    assert settings.agent_llm_base_url is not None
    assert settings.agent_llm_api_key is not None
    assert settings.agent_llm_model is not None

    endpoint = settings.agent_llm_base_url.rstrip("/") + "/chat/completions"
    system_prompt = (
        "You are HealthReach AI, a strict evidence-grounded public-health planning assistant. "
        "ONLY use numbers, dates, geographic levels, and sources present in the provided "
        "verified evidence JSON. Never invent statistics, never downscale regional/national "
        "rates to provinces, never treat missing data as zero, and always state limitations."
    )
    payload = {
        "model": settings.agent_llm_model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": (
                    f"Question: {user_question}\n\n"
                    f"Deterministic synthesis:\n{deterministic_summary}\n\n"
                    f"Verified evidence JSON:\n{evidence_json[:8000]}"
                ),
            },
        ],
    }
    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.agent_llm_api_key}",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=settings.agent_llm_timeout_seconds) as response:
            decoded = json.loads(response.read(500_000).decode("utf-8"))
        choices = decoded.get("choices")
        if isinstance(choices, list) and choices:
            message = choices[0].get("message")
            if isinstance(message, dict) and isinstance(message.get("content"), str):
                content = message["content"].strip()
                if content:
                    allowed_tokens = _numeric_tokens(deterministic_summary) | _numeric_tokens(
                        evidence_json
                    )
                    answer_tokens = _numeric_tokens(content)
                    unsupported_tokens = answer_tokens - allowed_tokens
                    if unsupported_tokens:
                        return (
                            None,
                            "LLM response introduced unsupported numeric facts; "
                            "fell back to deterministic mode.",
                        )
                    return content, None
        return None, "LLM response did not contain usable text; fell back to deterministic mode."
    except HTTPError as error:
        if error.code == 429:
            return None, "LLM provider rate limit reached; fell back to deterministic mode."
        logger.warning("Optional LLM call returned HTTP %s", error.code)
        return None, f"LLM provider HTTP {error.code}; fell back to deterministic mode."
    except (URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        logger.warning("Optional LLM call failed; using deterministic fallback", exc_info=True)
        return None, "LLM provider unavailable or timed out; fell back to deterministic mode."
