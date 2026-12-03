"""Runs one model and prompt over a document set: cache first, then the limiter, retries and provider.

A run's results are its cache entries; the run writes a manifest (results/runs/<name>.json) naming the
cache key for each document, and the report reads those. Calls that still fail after the retries are
left out of the manifest and reported, so rerunning picks them up; they never reach the scores.
"""

import asyncio
import io
import json
import math
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

from extraction_evals.cache import Cache, cache_key
from extraction_evals.limiter import RateLimiter, RetryPolicy, with_retries
from extraction_evals.pdftext import text_layer
from extraction_evals.prompts import load_prompt
from extraction_evals.providers import Model, RateLimited, Request, Response, Transient

RUNS = Path("results/runs")
TOKENS_PER_PAGE = 1800  # a rough guess for pacing the limiter; the dry run counts real tokens


@dataclass(frozen=True)
class RunSpec:
    model: Model
    prompt: str
    document_set: str
    mode: str = "pdf"
    structured: bool = True
    tag: str = ""  # tells repeat runs of one configuration apart

    @property
    def name(self) -> str:
        parts = [self.document_set, self.model.name, self.prompt, self.mode]
        return "-".join(parts + ([] if self.structured else ["unstructured"]) + ([self.tag] if self.tag else []))


@dataclass
class CallResult:
    document: str
    key: str
    response: Response | None
    cached: bool
    error: str = ""
    retries: dict | None = None  # retries this call needed, by kind; None when it came from the cache


def build_requests(spec: RunSpec, directory: Path) -> list[Request]:
    prompt = load_prompt(spec.prompt, spec.structured)
    requests = []
    for pdf_path in sorted(directory.glob("*.pdf")):
        pdf = pdf_path.read_bytes()
        text = text_layer(pdf) if spec.mode == "text" else ""
        requests.append(Request(pdf_path.stem, pdf, spec.mode, prompt, spec.structured, text))
    return requests


def estimate_input_tokens(request: Request) -> int:
    if request.mode == "text":
        return len(request.text) // 3 + 400
    return len(PdfReader(io.BytesIO(request.pdf)).pages) * TOKENS_PER_PAGE + 400


async def execute(
    spec: RunSpec,
    requests: list[Request],
    provider,
    cache: Cache,
    limiter: RateLimiter,
    policy: RetryPolicy,
    offline: bool = False,
    concurrency: int = 4,
    clock=None,
) -> list[CallResult]:
    slots = asyncio.Semaphore(concurrency)

    async def one(request: Request) -> CallResult:
        key = cache_key(spec.model, request)
        if (hit := cache.get(spec.model, key)) is not None:
            return CallResult(request.document, key, hit, cached=True)
        if offline:
            return CallResult(request.document, key, None, cached=False, error="not in the cache")
        retries: dict[str, int] = {}

        def count(kind: str) -> None:
            retries[kind] = retries.get(kind, 0) + 1

        async with slots:
            await limiter.acquire(estimate_input_tokens(request))
            try:
                response = await with_retries(
                    lambda: provider.extract(spec.model, request), policy, clock or limiter.clock, on_retry=count
                )
            except (RateLimited, Transient) as error:
                failure = f"gave up after retries: {error}"
                return CallResult(request.document, key, None, cached=False, error=failure, retries=retries)
        cache.put(spec.model, key, request, response)
        return CallResult(request.document, key, response, cached=False, retries=retries)

    return list(await asyncio.gather(*(one(r) for r in requests)))


def write_manifest(
    spec: RunSpec, results: list[CallResult], directory: Path = RUNS, cache_dir: Path | None = None
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{spec.name}.json"
    manifest = {
        "model": spec.model.name,
        "model_id": spec.model.model_id,
        "prompt": spec.prompt,
        "set": spec.document_set,
        "mode": spec.mode,
        "structured": spec.structured,
        "documents": {r.document: r.key for r in sorted(results, key=lambda r: r.document) if r.response is not None},
    }
    if cache_dir is not None and cache_dir != Path("cache"):
        manifest["cache_dir"] = str(cache_dir)  # a repeat run kept apart from the main cache
    path.write_text(json.dumps(manifest, indent=2) + "\n")
    return path


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile: the smallest value with at least q of the values at or below it."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]
