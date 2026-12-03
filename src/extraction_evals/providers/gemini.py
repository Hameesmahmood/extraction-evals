"""Gemini through the official Google Gen AI SDK: the PDF as an inline part, structured output as a schema."""

import os
import re
import time

from google import genai
from google.genai import errors, types

from extraction_evals.providers import Model, RateLimited, Request, Response, Transient, parse_reply
from extraction_evals.schema import EXTRACTION_SCHEMA


def build_request(model: Model, request: Request) -> tuple[list, types.GenerateContentConfig]:
    if request.mode == "pdf":
        contents = [types.Part.from_bytes(data=request.pdf, mime_type="application/pdf"), request.prompt]
    else:
        contents = [f"<document>\n{request.text}\n</document>\n\n{request.prompt}"]
    config = types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=model.params.get("thinking_level", "low").upper()),
    )
    if request.structured:
        config.response_mime_type = "application/json"
        config.response_json_schema = EXTRACTION_SCHEMA
    return contents, config


def _retry_after(error: errors.APIError) -> float | None:
    """Gemini puts its hint in the error details as RetryInfo, e.g. "retryDelay": "17s"."""
    match = re.search(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", str(error.details))
    return float(match.group(1)) if match else None


class GeminiProvider:
    def __init__(self, client: genai.Client | None = None):
        self.client = client or genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

    async def extract(self, model: Model, request: Request) -> Response:
        contents, config = build_request(model, request)
        started = time.perf_counter()
        try:
            reply = await self.client.aio.models.generate_content(
                model=model.model_id, contents=contents, config=config
            )
        except errors.APIError as error:
            if error.code == 429:
                raise RateLimited(str(error), _retry_after(error)) from error
            if error.code and error.code >= 500:
                raise Transient(str(error)) from error
            raise
        latency = time.perf_counter() - started
        usage = reply.usage_metadata
        finish = reply.candidates[0].finish_reason if reply.candidates else None
        stop = getattr(finish, "value", str(finish or ""))
        text = reply.text or ""
        data, problem = parse_reply(text, "refusal" if stop in ("SAFETY", "PROHIBITED_CONTENT") else stop)
        output = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        return Response(
            raw=text,
            data=data,
            input_tokens=usage.prompt_token_count or 0,
            output_tokens=output,
            latency_s=round(latency, 3),
            stop_reason=stop,
            problem=problem,
        )

    async def count_input_tokens(self, model: Model, request: Request) -> int | None:
        contents, _ = build_request(model, request)
        try:
            counted = await self.client.aio.models.count_tokens(model=model.model_id, contents=contents)
        except errors.APIError as error:
            if error.code == 429:
                raise RateLimited(str(error), _retry_after(error)) from error
            if error.code and error.code >= 500:
                raise Transient(str(error)) from error
            raise
        return counted.total_tokens
