"""What every provider takes and returns, the errors the runner retries, and the models in the eval.

A provider turns one Request into one Response. It raises RateLimited or Transient for failures worth
retrying (the runner retries them, never scores them) and returns a Response with `data=None` when the
model answered but the answer can't be used (a refusal, invalid JSON): that one is scored as wrong.
"""

import json
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Model:
    name: str  # short name used on the command line and in results
    provider: str
    model_id: str
    params: dict = field(default_factory=dict)  # provider-specific request settings, part of the cache key


# Thinking is kept to a minimum: extraction needs reading, not long reasoning, and thinking tokens bill
# as output. Claude Haiku 5.5 can turn it off; Sonnet 5.5's off switch is "between_tools"; Opus 5.5
# can't turn it off, so it runs at low effort. No refusal fallbacks: in an eval, a fallback would
# quietly answer with a different model under this model's name.
MODELS = {
    "haiku": Model("haiku", "claude", "claude-haiku-5-5", {"thinking": {"type": "disabled"}}),
    "sonnet": Model("sonnet", "claude", "claude-sonnet-5-5", {"thinking": {"type": "between_tools"}}),
    "opus": Model("opus", "claude", "claude-opus-5-5", {"output_config": {"effort": "low"}}),
    # On the free tier. Gemini 3.8 and 3.6 Flash answered "503: high demand" on 2 December 2026, and 3.5
    # Flash-Lite worked first time; as a light model it also pairs naturally with Claude Haiku.
    "gemini": Model("gemini", "gemini", "gemini-3.5-flash-lite", {"thinking_level": "low"}),
}


@dataclass(frozen=True)
class Request:
    document: str
    pdf: bytes
    mode: str  # "pdf": the document itself; "text": its text layer only
    prompt: str
    structured: bool
    text: str = ""  # the text layer, when mode is "text"


@dataclass
class Response:
    raw: str  # the model's reply as returned
    data: dict | None  # the parsed answer, or None if it can't be used
    input_tokens: int
    output_tokens: int
    latency_s: float
    stop_reason: str = ""
    problem: str = ""  # why data is None


class RateLimited(Exception):
    """A 429. `retry_after` is the provider's own hint in seconds, when it gives one."""

    def __init__(self, message: str = "rate limited", retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class Transient(Exception):
    """A timeout, a dropped connection or a 5xx: worth retrying."""


class Provider(Protocol):
    async def extract(self, model: Model, request: Request) -> Response: ...

    async def count_input_tokens(self, model: Model, request: Request) -> int | None: ...


def parse_reply(text: str, stop_reason: str = "") -> tuple[dict | None, str]:
    """The answer as a dict, or None and why not. Code fences are stripped, as any real caller would."""
    if stop_reason == "refusal":
        return None, "refusal"
    if stop_reason in ("max_tokens", "MAX_TOKENS"):
        return None, "cut off at max_tokens"
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[1] if "\n" in body else ""
        body = body.rsplit("```", 1)[0]
    try:
        data = json.loads(body)
    except json.JSONDecodeError as error:
        return None, f"invalid JSON: {error.msg}"
    if not isinstance(data, dict):
        return None, "not a JSON object"
    return data, ""
