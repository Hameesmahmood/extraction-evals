"""A provider for tests: answers from a table, takes simulated time, and can enforce a rate limit."""

import json

from extraction_evals.providers import Model, RateLimited, Request, Response


class FakeProvider:
    def __init__(self, answers: dict[str, dict], clock, latency_s: float = 0.0, limit_per_minute: int | None = None):
        self.answers, self.clock, self.latency_s, self.limit = answers, clock, latency_s, limit_per_minute
        self.accepted: list[float] = []
        self.rejected = 0

    @property
    def calls(self) -> int:
        return len(self.accepted) + self.rejected

    async def extract(self, model: Model, request: Request) -> Response:
        now = self.clock.now()
        if self.limit is not None and sum(1 for t in self.accepted if now - t < 60) >= self.limit:
            self.rejected += 1
            raise RateLimited("429 from the fake provider")
        self.accepted.append(now)
        await self.clock.sleep(self.latency_s)
        data = self.answers[request.document]
        return Response(raw=json.dumps(data), data=data, input_tokens=1500, output_tokens=300, latency_s=self.latency_s)

    async def count_input_tokens(self, model: Model, request: Request) -> int | None:
        return 1500
