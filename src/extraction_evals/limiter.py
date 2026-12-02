"""Staying under a provider's limits, and retrying when it says no anyway.

The limiter is a pair of token buckets, one for requests a minute and one for input tokens a minute,
refilled continuously. A call waits until both have room. Each bucket holds only 10 seconds' worth:
providers count per minute, and a bucket holding a whole minute's worth would let a full burst through
on top of the steady rate, nearly twice the limit in the first minute. With 10 seconds' worth, no
60-second window gets more than about 1.17 times the configured rate, so configure it below the
provider's limit. A request bigger than the bucket goes through when the bucket is full and leaves a
debt, so large requests are still paced by their real size. Retries wait for the provider's own
`retry-after` hint when it gives one, and otherwise back off exponentially with full jitter, so
callers that failed together don't all come back together. The clock is injected, so tests run
minutes of simulated waiting in milliseconds.
"""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from extraction_evals.providers import RateLimited, Transient


class RealClock:
    def now(self) -> float:
        return time.monotonic()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


class FakeClock:
    """Time moves only when someone sleeps. For tests."""

    def __init__(self):
        self.t = 0.0

    def now(self) -> float:
        return self.t

    async def sleep(self, seconds: float) -> None:
        self.t += max(seconds, 0.0)
        await asyncio.sleep(0)


class _Bucket:
    BURST_SECONDS = 10

    def __init__(self, per_minute: float, clock):
        self.capacity = max(1.0, per_minute * self.BURST_SECONDS / 60)
        self.level = self.capacity
        self.rate = per_minute / 60
        self.clock = clock
        self.updated = clock.now()

    def wait_for(self, amount: float) -> float:
        now = self.clock.now()
        self.level = min(self.capacity, self.level + (now - self.updated) * self.rate)
        self.updated = now
        need = min(amount, self.capacity)  # a call bigger than the bucket waits for a full one
        # The tolerance matters: a shortfall of 1e-16 gives a wait too small to move a clock reading 60.0,
        # and the caller would spin forever.
        return 0.0 if self.level >= need - 1e-9 else (need - self.level) / self.rate

    def take(self, amount: float) -> None:
        self.level -= amount  # can go below zero: the next calls wait out the debt


class RateLimiter:
    def __init__(self, requests_per_minute: float, tokens_per_minute: float | None = None, clock=None):
        self.clock = clock or RealClock()
        self.requests = _Bucket(requests_per_minute, self.clock)
        self.tokens = _Bucket(tokens_per_minute, self.clock) if tokens_per_minute else None
        self._lock = asyncio.Lock()  # first come, first served

    async def acquire(self, tokens: int = 0) -> None:
        async with self._lock:
            while True:
                wait = self.requests.wait_for(1)
                if self.tokens:
                    wait = max(wait, self.tokens.wait_for(tokens))
                if wait <= 0:
                    self.requests.take(1)
                    if self.tokens:
                        self.tokens.take(tokens)
                    return
                await self.clock.sleep(wait)


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 6
    base_s: float = 1.0
    cap_s: float = 60.0

    def backoff(self, attempt: int, rng: random.Random) -> float:
        return rng.uniform(0, min(self.cap_s, self.base_s * 2**attempt))


NO_RETRIES = RetryPolicy(attempts=1)


async def with_retries(call: Callable[[], Awaitable], policy: RetryPolicy, clock=None, rng=None, on_retry=None):
    """Runs `call`, retrying rate limits and transient failures; anything else propagates at once.
    `on_retry(kind)` is told about each retry ("rate_limited" or "transient"), for counting."""
    clock = clock or RealClock()
    rng = rng or random.Random()
    for attempt in range(policy.attempts):
        try:
            return await call()
        except RateLimited as error:
            if attempt == policy.attempts - 1:
                raise
            delay = error.retry_after if error.retry_after is not None else policy.backoff(attempt, rng)
            kind = "rate_limited"
        except Transient:
            if attempt == policy.attempts - 1:
                raise
            delay = policy.backoff(attempt, rng)
            kind = "transient"
        if on_retry:
            on_retry(kind)
        await clock.sleep(delay)
    raise AssertionError("unreachable")
