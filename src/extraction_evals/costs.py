"""What calls cost: token counts times the prices in prices.toml. The cache is the ledger."""

import tomllib
from pathlib import Path

PRICES = Path("prices.toml")


def load_prices(path: Path = PRICES) -> dict[str, tuple[float, float]]:
    table = tomllib.loads(path.read_text())
    return {name: (row["input"], row["output"]) for name, row in table.items()}


def cost(prices: dict[str, tuple[float, float]], model: str, input_tokens: int, output_tokens: int) -> float:
    input_price, output_price = prices[model]
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


def spent(cache, prices: dict[str, tuple[float, float]]) -> float:
    """Everything spent so far: every paid call is in the cache with its token counts."""
    return sum(cost(prices, model, i, o) for model, i, o in cache.all_usage() if model in prices)
