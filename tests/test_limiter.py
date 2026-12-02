import asyncio
import random

import pytest

from extraction_evals.limiter import NO_RETRIES, FakeClock, RateLimiter, RetryPolicy, with_retries
from extraction_evals.providers import RateLimited, Transient


def run(coro):
    return asyncio.run(coro)


def test_requests_are_spaced_to_the_limit_with_only_a_small_burst():
    clock = FakeClock()
    limiter = RateLimiter(requests_per_minute=10, clock=clock)

    async def go():
        times = []
        for _ in range(20):
            await limiter.acquire()
            times.append(clock.now())
        return times

    times = run(go())
    # The bucket holds 10 seconds' worth (1.67 requests): one goes at once, the next after 2 s, then one
    # every 6 s. A full minute's bucket would have let 10 through at once.
    assert times[:2] == [0.0, pytest.approx(2.0)]
    assert all(b - a == pytest.approx(6.0) for a, b in zip(times[1:], times[2:], strict=False))


def test_no_minute_gets_more_than_the_limit_plus_the_small_burst():
    clock = FakeClock()
    limiter = RateLimiter(requests_per_minute=30, clock=clock)

    async def go():
        times = []
        for _ in range(120):
            await limiter.acquire()
            times.append(clock.now())
        return times

    times = run(go())
    busiest = max(sum(1 for t in times if start <= t < start + 60) for start in times)
    assert busiest <= 30 * 1.17 + 1


def test_a_request_bigger_than_the_bucket_is_paced_by_its_real_size():
    clock = FakeClock()
    limiter = RateLimiter(requests_per_minute=100, tokens_per_minute=6000, clock=clock)  # 100 tokens a second

    async def go():
        await limiter.acquire(5000)  # the bucket holds 1,000: it goes now and leaves a 4,000-token debt
        await limiter.acquire(5000)  # waits to repay the debt and refill the bucket: 5,000 / 100 = 50 s

    run(go())
    assert clock.now() == pytest.approx(50.0)


def test_retry_after_is_honoured_exactly():
    clock, calls = FakeClock(), []

    async def flaky():
        calls.append(clock.now())
        if len(calls) < 3:
            raise RateLimited(retry_after=17)
        return "ok"

    assert run(with_retries(flaky, RetryPolicy(), clock)) == "ok"
    assert calls == [0, 17, 34]


def test_backoff_without_a_hint_grows_and_is_jittered():
    policy, rng = RetryPolicy(base_s=1, cap_s=60), random.Random(1)
    for attempt in range(8):
        delays = [policy.backoff(attempt, rng) for _ in range(200)]
        assert min(delays) >= 0 and max(delays) <= min(60, 2**attempt)
        assert len(set(delays)) > 150  # spread out, so failed callers don't return together


def test_it_gives_up_after_the_last_attempt():
    clock = FakeClock()

    async def always_down():
        raise Transient("503")

    with pytest.raises(Transient):
        run(with_retries(always_down, RetryPolicy(attempts=3), clock, random.Random(0)))


def test_other_errors_are_not_retried():
    calls = []

    async def bad_request():
        calls.append(1)
        raise ValueError("400: invalid schema")

    with pytest.raises(ValueError):
        run(with_retries(bad_request, RetryPolicy(), FakeClock()))
    assert calls == [1]


def test_no_retries_means_one_attempt():
    clock = FakeClock()

    async def limited():
        raise RateLimited(retry_after=1)

    with pytest.raises(RateLimited):
        run(with_retries(limited, NO_RETRIES, clock))
    assert clock.now() == 0


def test_a_rounding_shortfall_doesnt_stall_the_clock():
    # 4.5 a minute refills 0.075 a second; after enough waits the level can sit a hair under 1.
    clock = FakeClock()
    limiter = RateLimiter(requests_per_minute=4.5, clock=clock)

    async def go():
        for _ in range(40):
            await limiter.acquire()

    run(asyncio.wait_for(go(), timeout=5))
    assert clock.now() == pytest.approx(39 * 60 / 4.5)


def test_each_retry_is_reported_by_kind():
    clock, kinds, attempts = FakeClock(), [], []

    async def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise RateLimited(retry_after=1)
        if len(attempts) == 2:
            raise Transient("503")
        return "ok"

    assert run(with_retries(flaky, RetryPolicy(), clock, random.Random(0), on_retry=kinds.append)) == "ok"
    assert kinds == ["rate_limited", "transient"]
