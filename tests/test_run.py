import asyncio
import json
from pathlib import Path

import pytest

from extraction_evals.cache import Cache, cache_key
from extraction_evals.costs import cost, load_prices, spent
from extraction_evals.generate import generate_set
from extraction_evals.limiter import NO_RETRIES, FakeClock, RateLimiter, RetryPolicy
from extraction_evals.providers import MODELS, Model, Request
from extraction_evals.providers.fake import FakeProvider
from extraction_evals.run import RunSpec, build_requests, execute, percentile, write_manifest

HAIKU = MODELS["haiku"]


@pytest.fixture
def documents(tmp_path, monkeypatch):
    monkeypatch.chdir(Path(__file__).parent.parent)  # prompts/ and prices.toml live at the repo root
    directory = tmp_path / "docs"
    truths = generate_set(directory, seed=21, count=12)
    answers = {t.document: t.invoice.model_dump(mode="json") for t in truths}
    return directory, answers


def request(**changes) -> Request:
    values = dict(document="0001", pdf=b"%PDF fake", mode="pdf", prompt="Extract.", structured=True)
    values.update(changes)
    return Request(**values)


def test_the_cache_key_changes_with_everything_that_shapes_the_answer():
    base = cache_key(HAIKU, request())
    assert cache_key(HAIKU, request()) == base
    variants = [
        cache_key(MODELS["sonnet"], request()),
        cache_key(Model("haiku", "claude", "claude-haiku-5-5", {"thinking": {"type": "adaptive"}}), request()),
        cache_key(HAIKU, request(prompt="Extract carefully.")),
        cache_key(HAIKU, request(pdf=b"%PDF other")),
        cache_key(HAIKU, request(mode="text")),
        cache_key(HAIKU, request(structured=False)),
    ]
    assert base not in variants and len(set(variants)) == len(variants)
    assert cache_key(HAIKU, request(document="9999")) == base  # the name doesn't matter, the bytes do


def run_once(directory, answers, cache, provider, limiter, policy=None, offline=False, concurrency=4):
    spec = RunSpec(HAIKU, "v1", "dev")
    policy = policy or RetryPolicy()
    return spec, asyncio.run(
        execute(
            spec,
            build_requests(spec, directory),
            provider,
            cache,
            limiter,
            policy,
            offline=offline,
            concurrency=concurrency,
            clock=limiter.clock,
        )
    )


def test_a_second_run_comes_from_the_cache_and_costs_nothing(documents, tmp_path):
    directory, answers = documents
    cache, clock = Cache(tmp_path / "cache"), FakeClock()
    provider = FakeProvider(answers, clock)
    _, first = run_once(directory, answers, cache, provider, RateLimiter(1000, clock=clock))
    assert provider.calls == 12 and not any(r.cached for r in first)
    _, second = run_once(directory, answers, cache, provider, RateLimiter(1000, clock=clock))
    assert provider.calls == 12 and all(r.cached for r in second)
    assert [r.response.data for r in first] == [r.response.data for r in second]


def test_offline_reports_misses_instead_of_calling(documents, tmp_path):
    directory, answers = documents
    clock = FakeClock()
    provider = FakeProvider(answers, clock)
    _, results = run_once(
        directory, answers, Cache(tmp_path / "empty"), provider, RateLimiter(1000, clock=clock), offline=True
    )
    assert provider.calls == 0 and all(r.error == "not in the cache" for r in results)


def test_switched_off_the_limiter_and_retries_lose_calls_to_429s(documents, tmp_path):
    directory, answers = documents
    # A provider that rejects anything past 5 requests a minute, and 12 documents, 4 at a time.
    clock = FakeClock()
    provider = FakeProvider(answers, clock, latency_s=2, limit_per_minute=5)
    _, without = run_once(
        directory, answers, Cache(tmp_path / "a"), provider, RateLimiter(10_000, clock=clock), policy=NO_RETRIES
    )
    lost = [r for r in without if r.response is None]
    assert len(lost) >= 5 and all("gave up" in r.error for r in lost)

    clock = FakeClock()
    provider = FakeProvider(answers, clock, latency_s=2, limit_per_minute=5)
    _, with_both = run_once(directory, answers, Cache(tmp_path / "b"), provider, RateLimiter(4.5, clock=clock))
    assert all(r.response is not None for r in with_both)
    assert provider.rejected == 0  # the limiter kept it under the limit; the retries were never needed


def test_retries_alone_recover_from_429s_but_spend_extra_calls(documents, tmp_path):
    directory, answers = documents
    clock = FakeClock()
    provider = FakeProvider(answers, clock, latency_s=2, limit_per_minute=5)
    _, results = run_once(
        directory,
        answers,
        Cache(tmp_path / "c"),
        provider,
        RateLimiter(10_000, clock=clock),
        policy=RetryPolicy(attempts=12, base_s=5, cap_s=60),
    )
    assert all(r.response is not None for r in results)
    assert provider.rejected > 0


def test_the_manifest_names_each_documents_cache_entry(documents, tmp_path):
    directory, answers = documents
    clock = FakeClock()
    spec, results = run_once(
        directory, answers, Cache(tmp_path / "cache"), FakeProvider(answers, clock), RateLimiter(1000, clock=clock)
    )
    manifest = json.loads(write_manifest(spec, results, tmp_path / "runs").read_text())
    assert manifest["model_id"] == "claude-haiku-5-5" and len(manifest["documents"]) == 12
    assert set(manifest["documents"].values()) == {r.key for r in results}


def test_spend_is_counted_from_the_cache(documents, tmp_path):
    directory, answers = documents
    cache, clock = Cache(tmp_path / "cache"), FakeClock()
    run_once(directory, answers, cache, FakeProvider(answers, clock), RateLimiter(1000, clock=clock))
    prices = load_prices()
    assert spent(cache, prices) == pytest.approx(12 * cost(prices, "haiku", 1500, 300))
    assert cost(prices, "sonnet", 1_000_000, 100_000) == pytest.approx(3.0)


def test_nearest_rank_percentiles():
    values = [float(v) for v in range(1, 101)]
    assert (percentile(values, 0.5), percentile(values, 0.95)) == (50.0, 95.0)


def test_a_run_counts_the_retries_each_call_needed(documents, tmp_path):
    directory, answers = documents
    clock = FakeClock()
    provider = FakeProvider(answers, clock, latency_s=2, limit_per_minute=5)
    _, results = run_once(
        directory,
        answers,
        Cache(tmp_path / "d"),
        provider,
        RateLimiter(10_000, clock=clock),
        policy=RetryPolicy(attempts=12, base_s=5, cap_s=60),
    )
    assert sum(r.retries.get("rate_limited", 0) for r in results) == provider.rejected > 0
