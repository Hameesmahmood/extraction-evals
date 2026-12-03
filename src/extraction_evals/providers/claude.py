"""Claude through the official Anthropic SDK: the PDF as a document block, structured output as a schema."""

import base64
import time

import anthropic

from extraction_evals.providers import Model, RateLimited, Request, Response, Transient, parse_reply
from extraction_evals.schema import EXTRACTION_SCHEMA

MAX_TOKENS = 16000  # a ceiling, not a target: only tokens actually generated are billed


def _content(request: Request) -> list[dict]:
    if request.mode == "pdf":
        document = {
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": base64.standard_b64encode(request.pdf).decode(),
            },
        }
        return [document, {"type": "text", "text": request.prompt}]
    return [{"type": "text", "text": f"<document>\n{request.text}\n</document>\n\n{request.prompt}"}]


def build_params(model: Model, request: Request) -> dict:
    params = {
        "model": model.model_id,
        "max_tokens": MAX_TOKENS,
        "messages": [{"role": "user", "content": _content(request)}],
        **{k: v for k, v in model.params.items() if k != "output_config"},
    }
    output_config = dict(model.params.get("output_config", {}))
    if request.structured:
        output_config["format"] = {"type": "json_schema", "schema": EXTRACTION_SCHEMA}
    if output_config:
        params["output_config"] = output_config
    return params


def _retry_after(error: anthropic.APIStatusError) -> float | None:
    try:
        return float(error.response.headers.get("retry-after"))
    except (TypeError, ValueError):
        return None


class ClaudeProvider:
    def __init__(self, client: anthropic.AsyncAnthropic | None = None):
        # The SDK's own retries are off: the runner's limiter and backoff are the ones being measured.
        self.client = client or anthropic.AsyncAnthropic(max_retries=0, timeout=180.0)

    async def extract(self, model: Model, request: Request) -> Response:
        started = time.perf_counter()
        try:
            message = await self.client.messages.create(**build_params(model, request))
        except anthropic.RateLimitError as error:
            raise RateLimited(str(error), _retry_after(error)) from error
        except (anthropic.InternalServerError, anthropic.RequestTimeoutError, anthropic.APIConnectionError) as error:
            raise Transient(str(error)) from error
        latency = time.perf_counter() - started
        text = "".join(block.text for block in message.content if block.type == "text")
        data, problem = parse_reply(text, message.stop_reason or "")
        return Response(
            raw=text,
            data=data,
            input_tokens=message.usage.input_tokens,
            output_tokens=message.usage.output_tokens,
            latency_s=round(latency, 3),
            stop_reason=message.stop_reason or "",
            problem=problem,
        )

    async def count_input_tokens(self, model: Model, request: Request) -> int | None:
        params = build_params(model, request)
        try:
            counted = await self.client.messages.count_tokens(model=params["model"], messages=params["messages"])
        except anthropic.RateLimitError as error:
            raise RateLimited(str(error), _retry_after(error)) from error
        except (anthropic.InternalServerError, anthropic.RequestTimeoutError, anthropic.APIConnectionError) as error:
            raise Transient(str(error)) from error
        return counted.input_tokens
