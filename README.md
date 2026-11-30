# Extraction evals

A test bench that scores LLMs on pulling typed fields out of messy invoices: invoice numbers, dates,
totals, line items. It generates synthetic invoices whose correct answers are known, runs Claude and
Gemini models with different prompts over them, scores every field, and compares accuracy, cost and
latency against a non-LLM baseline. One command reruns the whole eval from cached responses, with no
API key.

**Status:** in progress. See the [implementation plan](docs/IMPLEMENTATION_PLAN.md).

## Run the tests

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
```
