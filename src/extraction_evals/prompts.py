"""Prompt versions, read from prompts/<version>.md. A prompt's text is part of every cache key."""

from pathlib import Path

from extraction_evals.schema import HEADER_FIELDS

PROMPTS = Path("prompts")

# Only for the experiment that switches structured output off: the schema then has to be described in
# words, and nothing guarantees the reply parses.
UNSTRUCTURED_SUFFIX = (
    "\n\nReply with only a JSON object with exactly these keys: "
    + ", ".join(HEADER_FIELDS)
    + ", and line_items (a list of objects with description, quantity, unit_price and amount)."
)


def load_prompt(version: str, structured: bool = True) -> str:
    path = PROMPTS / f"{version}.md"
    if not path.exists():
        raise FileNotFoundError(f"No prompt {path}")
    text = path.read_text().strip()
    return text if structured else text + UNSTRUCTURED_SUFFIX
