# Results: extraction evals

The question: how well do LLMs pull typed fields out of messy invoices, compared with each other,
with two prompts, and with a non-LLM baseline, and what do they cost?

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-dark.svg">
  <img alt="Dot plot of field accuracy for each method on the test and unseen sets. Rules: 75.9% on test, 39.9% on unseen. Gemini 3.5 Flash-Lite, Claude Haiku 5.5, Claude Sonnet 5.5 and Claude Opus 5.5: 99.9% to 100% on both (Opus run on unseen only). Cost per 1,000 unseen invoices: rules $0, Gemini free tier, Haiku $0.77, Sonnet $15.35, Opus $30.73." src="results-light.svg" width="820">
</picture>

Every number below is rebuilt from the committed cache by `python -m extraction_evals report`, which
writes `results/summary.json` and `results/tables.md`. CI runs it with `--check` on every push and
fails if the committed results differ from what the cache rebuilds. Runs were made on 2 and 3
December 2026.

"Fields right" counts the nine single-value fields of each invoice (invoice number, dates, names,
currency, subtotal, tax, total); line items are scored separately, as F1. Where a run made no errors,
a bootstrap interval collapses to nothing, so the tables give the rule-of-three bound instead: with no
errors in N fields, the 95% upper bound on the error rate is 3/N (0.3% for the test set's 1,080
fields, 1.0% for the unseen set's 288).

Each model ran with the least thinking it allows: off for Haiku and Sonnet (Sonnet's off switch is
"between tools"), the lowest effort for Opus, which can't turn thinking off, and a low thinking level
for Gemini. The prompts are [v1](../prompts/v1.md) and [v2](../prompts/v2.md).

## The test set (120 invoices)

| Method | Prompt | Fields right (95% CI) | Line items F1 | Invoices fully right | Cost per 1,000 | p50 / p95 latency |
| --- | --- | --- | --- | --- | --- | --- |
| Rules baseline | | 75.9% (68.0 to 83.1) | 89.5% | 75.0% | $0 | |
| Gemini 3.5 Flash-Lite | v1 | 98.9% (98.2 to 99.5) | 99.4% | 90.0% | free tier | 2.23 s / 6.41 s |
| Gemini 3.5 Flash-Lite | v2 | 100.0% (no errors) | 99.9% | 98.3% | free tier | 1.70 s / 5.54 s |
| Claude Haiku 5.5 | v1 | 99.4% (99.0 to 99.8) | 99.5% | 94.2% | $0.61 | 2.30 s / 6.88 s |
| Claude Haiku 5.5 | v2 | 99.9% (99.6 to 100.0) | 100.0% | 99.2% | $0.65 | 2.36 s / 6.94 s |
| Claude Sonnet 5.5 | v2 | 100.0% (no errors) | 100.0% | 100.0% | $12.98 | 3.11 s / 11.07 s |

The test set is like the development set: four layouts, five countries' formats, distractors (a
purchase order number next to the invoice number, an earlier invoice's amount and date), absent
fields, multi-page invoices, and the hard tier: a quarter of the invoices scanned (half of those at
fax or phone-photo quality), discounts, deposits already paid, and ship-to companies that aren't
the customer.

## The unseen set (32 invoices)

| Method | Fields right (95% CI) | Line items F1 | Cost per 1,000 | p50 / p95 latency |
| --- | --- | --- | --- | --- |
| Rules baseline | 39.9% (34.4 to 45.1) | 0.0% | $0 | |
| Gemini 3.5 Flash-Lite | 100.0% (no errors) | 100.0% | free tier | 2.06 s / 6.03 s |
| Claude Haiku 5.5 | 100.0% (no errors) | 100.0% | $0.77 | 2.43 s / 7.83 s |
| Claude Sonnet 5.5 | 100.0% (no errors) | 100.0% | $15.35 | 3.10 s / 10.97 s |
| Claude Opus 5.5 | 100.0% (no errors) | 100.0% | $30.73 | 3.71 s / 14.67 s |

All with prompt v2. The unseen set uses only things neither other set contains: a narrow receipt
layout with two-line items, a grid of labelled boxes with the item columns reordered, labels like
"Bill No." and "Grand total", and Swiss (`1'234.50`) and Indian (`1,23,456.50`) amounts. It has no
scans, so the rules' drop there comes from the unfamiliar formats alone. Opus ran on this set only: unseen invoices cost
Haiku and Sonnet about 18% more each than test ones, so the test set would have cost Opus about $3.10,
and with the $2.40 already spent by then, that would have passed the project's $5 budget.

## Which differences are real

Paired bootstrap on the same documents, 2,000 resamples; "clear" means the 95% interval excludes zero.

| Comparison | Difference | 95% CI | Clear? |
| --- | --- | --- | --- |
| Haiku: prompt v2 over v1 (test) | +0.5 points | +0.1 to +0.9 | yes |
| Gemini: prompt v2 over v1 (test) | +1.1 points | +0.5 to +1.8 | yes |
| Haiku v2 over the rules (test) | +24.0 points | +16.9 to +31.9 | yes |
| Haiku v2 over the rules (unseen) | +60.1 points | +54.9 to +65.6 | yes |
| Sonnet v2 over Haiku v2 (test) | +0.1 points | 0.0 to +0.4 | no |
| Gemini v2 over Haiku v2 (test) | +0.1 points | 0.0 to +0.4 | no |
| Any model against another (unseen) | 0 | all perfect: nothing to compare | |

## What the models got wrong

Every error on the test set, counting an invoice's line items as one entry (`results/summary.json`
has the per-field and per-tag breakdowns):

- **Claude Haiku 5.5, prompt v1: 7 errors.** Three totals given as the balance due on invoices with a
  deposit, one subtotal taken after the discount, one tax of 0 where the invoice charges none, a
  customer name misread on a fax ("Coppertine" for "Copperline"), and only 38 of 45 line items
  matched on a multi-page phone photo.
- **Haiku, prompt v2: 1 error.** The fax misreading.
- **Gemini 3.5 Flash-Lite, prompt v1: 13 errors.** Six subtotals taken after the discount, four taxes
  of 0 where there is none, one invented due date, a misread name on a fax, and the same phone photo's
  line items.
- **Gemini, prompt v2: 2 errors.** One line item missed on each of two fax invoices.

So prompt v2 fixed every error of the kinds its definitions describe (the total before a deposit,
the subtotal before a discount, null for a tax that isn't charged). On this run it also fixed the phone
photo's line items for both models and Gemini's fax misreading, which it doesn't target. What's left is
reading degraded scans.

## Each concept switched off

| Concept | With it | Switched off | Source |
| --- | --- | --- | --- |
| Structured output | Haiku v2: 0 unusable of 120, 99.9%, line-item F1 100% | Asking for JSON in the prompt instead (Haiku only): still 0 unusable and 99.9%; line-item F1 99.4% | `test-haiku-v2-pdf-unstructured` |
| Normalisation | Haiku v2 scores 99.9% | Comparing raw strings, the same answers score 97.2% | `experiments.normalisation_off` |
| Null for absent fields | A simulated model (Haiku's answers with a due date and a tax filled in wherever there is none) scores 96.6%, against 99.9% for Haiku's real answers | Skipping absent fields when scoring, both score 99.9% | `experiments.absent_fields` |
| The PDF itself as input | Haiku v2 scores 99.9% | Sending only the text layer: 75.9%, exactly the rules' score on every metric. Both get every invoice with a text layer fully right and read nothing from the scans, which have none | `test-haiku-v2-text` |
| Held-out test set | Prompt v2 was written from the field definitions, not tuned on errors (on the development set Haiku made none, Gemini v1 two) | Not an experiment: development and test scores are both published, so a gap would show | `results/tables.md` |
| Response cache | `report` rebuilds every result exactly, for $0 | Three live reruns of the same configuration (24 invoices each) differed in 1 or 2 replies' wording, and in no field | `experiments.cache_off` |
| Rate limiter and backoff | Against a fake provider that rejects anything past 5 requests a minute, no call is lost | Without them, 5 or more of 12 calls fail with 429 | `tests/test_run.py` |
| Baseline | Every model is compared with the rules | | |

Two results went against expectations and are reported as measured: structured output made no
difference to whether Haiku's replies parsed (it wrote valid JSON when asked), and live reruns barely
drifted (with thinking off, Haiku is close to deterministic). The cache still makes reruns free and
exact.

## Retries and the free tier

From the run output (retries aren't stored in the cache, so `report` can't rebuild these):

- **Gemini's free tier pushed back.** On 2 December, Gemini 3.8 Flash and 3.6 Flash answered "503:
  high demand" to the first call, so the eval uses 3.5 Flash-Lite. The first development run took
  about 15 minutes for 24 calls, most of it waiting. On 3 December the unseen run needed 25 retries
  after 503s, and one invoice still failed after six attempts; the run wrote no manifest, and a
  rerun completed that one invoice from where it stopped.
- **Claude** returned no 429s at 40 requests a minute. Every early Claude run reported 4 retries that
  weren't the server's: a bug in the run command, which reused a client across two event loops. It's
  fixed, and the next run reported 0.

## Cost

Measured spend for the whole project, from token counts in the cache and `prices.toml` (Anthropic's
listed prices on 3 November 2026, not re-checked when the runs were made): about $3.40, of a $5
budget enforced by `run --budget`. Haiku made
656 calls for $0.36; Sonnet 152 for $2.05; Opus 32 for $0.98; Gemini 344, free.

## Limits

- **Synthetic invoices.** Generated from templates with known answers, in English. Real invoices vary
  more: handwriting, stamps, tables that span columns, other languages. The unseen set measures some
  of that variation; it can't measure all of it.
- **Near the ceiling.** Every model scores 99.9% to 100% with prompt v2, so this eval can't rank the
  models against each other. It shows that the cheapest ones are enough for documents like these,
  not that the others are no better on harder ones.
- **Prompt v2's gain is partly by construction.** The same author wrote the generator's traps and the
  definitions that resolve them.
- **Settings differ by model** (see above): each ran with the least thinking it allows, which isn't
  the same thing for every model.
- **Gemini's cost isn't comparable:** the free tier costs nothing, and its paid price wasn't checked.
- **Small sets.** 120 and 32 invoices: enough to separate the models from the rules and prompt v2 from
  v1, not enough to see differences of a tenth of a point.
- **One machine, two days.** Latency includes the network from one location, and the free tier's
  speed varied from one day to the next.
- **Opus on the unseen set only,** within the budget.
- **Gemini's free tier** may use prompts to improve Google's products; that's acceptable here only
  because every invoice is synthetic.

## Rerun it

No API key is needed to rebuild the results:

```bash
python -m extraction_evals report --offline        # rebuilds results/ from cache/ and checks nothing is missing
python -m extraction_evals baseline --set unseen   # the rules on any set
python3 tools/chart.py                             # redraws the chart
```

To run a model yourself, put keys in `.env` (see `.env.example`). Every run shows its estimated cost
first and refuses to start past `--budget`:

```bash
python -m extraction_evals run --model haiku --prompt v2 --set test --dry-run
python -m extraction_evals run --model haiku --prompt v2 --set test
```
