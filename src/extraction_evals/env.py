"""Loads API keys from .env without a dependency. Values are never printed or logged."""

import os
from pathlib import Path


def load_env(path: Path = Path(".env")) -> None:
    """Sets each KEY=value from the file, unless the variable is already set in the environment."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if value and key not in os.environ:
            os.environ[key] = value


def has_key(name: str) -> bool:
    return bool(os.environ.get(name))
