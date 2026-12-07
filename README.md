# Extraction evals

A test bench that scores LLMs on pulling typed fields out of messy invoices: invoice numbers, dates,
totals, line items. It generates synthetic invoices whose correct answers are known, runs Claude and
Gemini models with two prompts over them, scores every field, and compares accuracy, cost and latency
against a non-LLM baseline. One command rebuilds every result from cached responses, with no API key.

[![CI](https://github.com/Hameesmahmood/extraction-evals/actions/workflows/ci.yml/badge.svg)](https://github.com/Hameesmahmood/extraction-evals/actions/workflows/ci.yml)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/results-dark.svg">
  <img alt="Dot plot of field accuracy for each method on the test and unseen sets. Rules: 75.9% on test, 39.9% on unseen. Gemini 3.5 Flash-Lite, Claude Haiku 5.5, Claude Sonnet 5.5 and Claude Opus 5.5: 99.9% to 100% on both (Opus run on unseen only). Cost per 1,000 unseen invoices: rules $0, Gemini free tier, Haiku $0.77, Sonnet $15.35, Opus $30.73." src="docs/results-light.svg" width="820">
</picture>

**On invoices unlike the ones it was written for, a rules extractor gets 39.9% of fields right;
every model tested gets 100%, line items included.** The cheapest Claude model, Haiku 5.5, gets 99.9%
on the 120-invoice test set for $0.65 per 1,000 invoices; Sonnet 5.5 matches it at 20 times the
price. A prompt that defines each field (is the total before or after a deposit?) beats a plain one by
a small, clear margin, and fixed every error of the kinds it defines. [Every result, and how to
rebuild it](docs/RESULTS.md).

## The problem

Choosing a model for document extraction by trying a handful of PDFs and reading the answers misses
most of what matters: which fields fail and how often, whether the output even parses, what each
document costs, whether a cheaper model or a page of rules would do as well, and whether a prompt
change helped or only changed which documents fail.

Here the invoices are generated from known answers, every field is scored against them, every score
has a confidence interval, and a rules extractor sets the bar to beat.

```mermaid
flowchart LR
  G[Generator: seeded invoices + true values] --> D[(data/: PDFs and answers)]
  D --> R[Runner] -->|cache first| C[(cache/: every response)]
  R -->|limiter, retries| P[Claude / Gemini]
  D --> B[Rules baseline]
  C --> S[Scorer: normalise, compare, bootstrap] --> T[results/]
  B --> S
```

## The documents

| Set | Invoices | What's in it |
| --- | --- | --- |
| Development | 24 | For writing prompts and the baseline's rules |
| Test | 120 | Four layouts, five countries' date and number formats, distractors, absent fields, multi-page invoices, a quarter scanned (half of those at fax or phone-photo quality), discounts, deposits, ship-to companies |
| Unseen | 32 | Layouts, labels and number formats that neither other set uses, all with a text layer |

Each field has a written definition (the subtotal is before any discount; the total is after the
discount and before a deposit is taken off; the customer is the billed company, not the ship-to).
[Prompt v1](prompts/v1.md) asks for the fields plainly; [prompt v2](prompts/v2.md) states the
definitions. "Fields right" counts the nine single-value fields of each invoice; line items are
scored separately, as F1.

## Results

| On the test set | Prompt | Fields right | Cost per 1,000 |
| --- | --- | --- | --- |
| Rules baseline | | 75.9% (reads nothing from scans) | $0 |
| Gemini 3.5 Flash-Lite | v1 / v2 | 98.9% / 100.0% | free tier |
| Claude Haiku 5.5 | v1 / v2 | 99.4% / 99.9% | $0.61 / $0.65 |
| Claude Sonnet 5.5 | v2 | 100.0% | $12.98 |

On the unseen set the rules get 39.9% and no line items; Haiku, Gemini, Sonnet and Opus all get 100%
(no errors in 288 fields each, so a 95% upper bound of about 1% on the error rate). Prompt v2 beats v1 by
+0.5 points on Haiku (95% CI +0.1 to +0.9) and +1.1 on Gemini (+0.5 to +1.8); no model is clearly
better than another. Total spend for the whole project: about $3.40.

The models ran with the least thinking each allows: off for Haiku and Sonnet, the lowest effort for
Opus (which can't turn it off), and a low thinking level for Gemini. Gemini's free tier isn't
comparable on cost; its paid price wasn't checked.

## Each concept switched off

| Concept | With it | Switched off |
| --- | --- | --- |
| Normalisation | 99.9% | Raw string comparison marks correct answers wrong: 97.2% |
| Null for absent fields | A simulated model that invents missing values scores 96.6%, against 99.9% for Haiku's real answers | Skip absent fields and both score 99.9% |
| The PDF as input | 99.9% | Text layer only: 75.9%, exactly the rules' score: both get every text invoice right and read nothing from scans |
| Confidence intervals | Prompt v2's +0.5-point gain on Haiku is outside the noise (+0.1 to +0.9) | Sonnet's +0.1 over Haiku would read as a win; its interval includes zero |
| Rate limiter and backoff | No call lost against a provider that rejects past 5 a minute | 5 or more of 12 calls fail |
| Response cache | Every result rebuilds exactly, for $0 | Live reruns cost again; here they differed only in wording |
| Structured output | Haiku: 0 unusable of 120 | Haiku: still 0 unusable and the same field accuracy; line-item F1 99.4% against 100% |

Two of these went against expectations and are reported as measured: switching off structured output
and the cache made little difference with these models. [RESULTS.md](docs/RESULTS.md) has each one's
source.

## Rerun it

No API key needed to rebuild every result from the committed responses:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python -m extraction_evals report --offline        # rebuilds results/ from cache/
python -m extraction_evals baseline --set unseen   # the rules extractor on any set
python -m extraction_evals generate                # regenerates the invoices from their seeds
pytest                                             # all offline
```

To run a model yourself, copy `.env.example` to `.env` and add a key. Every run estimates its cost
first, and refuses to start past `--budget`:

```bash
python -m extraction_evals run --model haiku --prompt v2 --set test --dry-run
python -m extraction_evals run --model haiku --prompt v2 --set test
```

On macOS 12 on Intel, pypdfium2 has no prebuilt wheel; see the note in
[the plan](docs/IMPLEMENTATION_PLAN.md#decisions-made-while-building).

## Design decisions

- **Synthetic documents with known answers.** No labelling, nothing private sent to a provider, and
  every document's difficulty is tagged, so scores break down by what made a document hard.
- **Exact scoring, not an LLM judge.** The right answer to an extraction is a value. Normalisation
  (ISO dates, decimals to the cent, case-folded names) is written down and tested; ambiguous dates
  like `04/03/2026` can't score as right.
- **An unusable response counts as wrong on every field.** Rate limits and timeouts are retried, up
  to six attempts; a call that still fails leaves the run unfinished with no results written, and a
  rerun completes it from the cache. They never reach the scores; a refusal or invalid JSON does.
- **A held-out test set and an unseen set.** Prompts and rules were written against the development
  set only, and the unseen set measures how each method copes with documents it wasn't built for.
- **Every response is cached** under a hash of everything that shaped it (model, settings, prompt,
  schema, input mode, document bytes). Reruns are free, interrupted runs resume, and spend is counted
  from the cache.
- **No refusal fallbacks.** A fallback would quietly answer with a different model under this model's
  name.
- **The limiter's bucket holds 10 seconds' worth.** A minute's worth would let a full burst through on
  top of the steady rate, nearly twice a provider's per-minute limit.

## Limits

- **Synthetic, templated, English invoices.** Real documents vary more; the unseen set measures some
  of that, not all.
- **Near the ceiling.** With prompt v2 every model scores 99.9% to 100%, so this can't rank the
  models against each other. It shows the cheap ones are enough for documents like these, not that the
  others are no better on harder ones.
- **Prompt v2's gain is partly by construction:** the same author wrote the generator's traps and the
  definitions that resolve them.
- **Small sets** (120 and 32), **one machine, two days**, Opus run on the unseen set only within a $5
  budget, and Anthropic's prices as listed on 3 November 2026, not re-checked at run time.

## Layout

```
src/extraction_evals/  generator, baseline, scorer, providers (Claude, Gemini, fake), cache, limiter, runner, report
prompts/               v1 (plain) and v2 (field definitions)
data/                  the dev, test and unseen invoices with their true values
cache/                 every model response, committed
results/               run manifests, summary.json, tables.md
tools/chart.py         the chart
tests/                 pytest, all offline
docs/                  results, the implementation plan, the chart
```

Built with Python 3.13, the Anthropic and Google Gen AI SDKs, Pydantic, ReportLab, pypdf, pypdfium2
and Pillow.

## License

MIT
