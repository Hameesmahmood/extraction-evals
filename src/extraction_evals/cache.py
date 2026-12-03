"""The response cache: one JSON file per call, keyed by everything that shaped the answer.

The key hashes the provider, model, request settings, prompt text, schema (when structured), input
mode and the document's bytes. Change any of them and it's a different call. Files are committed, so
`--offline` can rebuild every result with no API key, and the cache doubles as the spend ledger: every
paid call is in it, with its token counts.
"""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from extraction_evals.providers import Model, Request, Response
from extraction_evals.schema import EXTRACTION_SCHEMA

CACHE = Path("cache")


def _sha(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def cache_key(model: Model, request: Request) -> str:
    parts = {
        "provider": model.provider,
        "model": model.model_id,
        "params": model.params,
        "prompt": _sha(request.prompt),
        "schema": _sha(json.dumps(EXTRACTION_SCHEMA, sort_keys=True)) if request.structured else None,
        "mode": request.mode,
        "document": _sha(request.pdf),
    }
    return _sha(json.dumps(parts, sort_keys=True))


class Cache:
    def __init__(self, root: Path = CACHE):
        self.root = root

    def path(self, model: Model, key: str) -> Path:
        return self.root / model.name / f"{key[:2]}" / f"{key}.json"

    def get(self, model: Model, key: str) -> Response | None:
        path = self.path(model, key)
        if not path.exists():
            return None
        stored = json.loads(path.read_text())
        return Response(**stored["response"])

    def put(self, model: Model, key: str, request: Request, response: Response) -> None:
        path = self.path(model, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "model": model.model_id,
            "document": request.document,
            "mode": request.mode,
            "structured": request.structured,
            "response": asdict(response),
        }
        path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")

    def all_usage(self):
        """(model name, input tokens, output tokens) for every stored call, in this cache and any nested
        under it (the repeat runs): what has been spent."""
        for path in self.root.rglob("*.json"):
            response = json.loads(path.read_text())["response"]
            yield path.parent.parent.name, response["input_tokens"], response["output_tokens"]
