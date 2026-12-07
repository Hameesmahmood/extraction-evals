# Results tables

Rebuilt by `python -m extraction_evals report`.

## Test set (120 invoices)

| Run | Field accuracy (95% CI) | Line items F1 | Exact documents | Unusable | Cost per 1,000 | p50 / p95 |
| --- | --- | --- | --- | --- | --- | --- |
| test-baseline | 75.9% (68.0% to 83.1%) | 89.5% | 75.0% | - | $0.00 | - |
| test-gemini-v1-pdf | 98.9% (98.2% to 99.5%) | 99.4% | 90.0% | 0 | $0.00 | 2.23 s / 6.41 s |
| test-gemini-v2-pdf | 100.0% (no errors in 1,080 fields; error rate under 0.3% at 95%) | 99.9% | 98.3% | 0 | $0.00 | 1.70 s / 5.54 s |
| test-haiku-v1-pdf | 99.4% (99.0% to 99.8%) | 99.5% | 94.2% | 0 | $0.61 | 2.30 s / 6.88 s |
| test-haiku-v2-pdf | 99.9% (99.6% to 100.0%) | 100.0% | 99.2% | 0 | $0.65 | 2.36 s / 6.94 s |
| test-haiku-v2-pdf-unstructured | 99.9% (99.6% to 100.0%) | 99.4% | 98.3% | 0 | $0.64 | 1.89 s / 7.35 s |
| test-haiku-v2-text | 75.9% (68.0% to 83.1%) | 89.5% | 75.0% | 0 | $0.41 | 2.05 s / 6.40 s |
| test-sonnet-v2-pdf | 100.0% (no errors in 1,080 fields; error rate under 0.3% at 95%) | 100.0% | 100.0% | 0 | $12.98 | 3.11 s / 11.07 s |

## Unseen set (32 invoices)

| Run | Field accuracy (95% CI) | Line items F1 | Exact documents | Unusable | Cost per 1,000 | p50 / p95 |
| --- | --- | --- | --- | --- | --- | --- |
| unseen-baseline | 39.9% (34.4% to 45.1%) | 0.0% | 0.0% | - | $0.00 | - |
| unseen-gemini-v2-pdf | 100.0% (no errors in 288 fields; error rate under 1.0% at 95%) | 100.0% | 100.0% | 0 | $0.00 | 2.06 s / 6.03 s |
| unseen-haiku-v2-pdf | 100.0% (no errors in 288 fields; error rate under 1.0% at 95%) | 100.0% | 100.0% | 0 | $0.77 | 2.43 s / 7.83 s |
| unseen-opus-v2-pdf | 100.0% (no errors in 288 fields; error rate under 1.0% at 95%) | 100.0% | 100.0% | 0 | $30.73 | 3.71 s / 14.67 s |
| unseen-sonnet-v2-pdf | 100.0% (no errors in 288 fields; error rate under 1.0% at 95%) | 100.0% | 100.0% | 0 | $15.35 | 3.10 s / 10.97 s |

## Development set (24 invoices)

| Run | Field accuracy (95% CI) | Line items F1 | Exact documents | Unusable | Cost per 1,000 | p50 / p95 |
| --- | --- | --- | --- | --- | --- | --- |
| dev-gemini-v1-pdf | 99.1% (97.7% to 100.0%) | 100.0% | 91.7% | 0 | $0.00 | 1.93 s / 2.67 s |
| dev-gemini-v2-pdf | 100.0% (no errors in 216 fields; error rate under 1.4% at 95%) | 100.0% | 100.0% | 0 | $0.00 | 1.59 s / 2.05 s |
| dev-haiku-v1-pdf | 100.0% (no errors in 216 fields; error rate under 1.4% at 95%) | 100.0% | 100.0% | 0 | $0.39 | 1.81 s / 2.53 s |
| dev-haiku-v2-pdf | 100.0% (no errors in 216 fields; error rate under 1.4% at 95%) | 100.0% | 100.0% | 0 | $0.42 | 2.29 s / 2.63 s |
| dev-haiku-v2-pdf-repeat1 | 100.0% (no errors in 216 fields; error rate under 1.4% at 95%) | 100.0% | 100.0% | 0 | $0.42 | 2.29 s / 2.61 s |
| dev-haiku-v2-pdf-repeat2 | 100.0% (no errors in 216 fields; error rate under 1.4% at 95%) | 100.0% | 100.0% | 0 | $0.42 | 2.20 s / 3.06 s |
| dev-haiku-v2-pdf-repeat3 | 100.0% (no errors in 216 fields; error rate under 1.4% at 95%) | 100.0% | 100.0% | 0 | $0.42 | 2.32 s / 2.96 s |

## Paired differences (B minus A, same documents)

| A | B | Difference | 95% CI | Clear? |
| --- | --- | --- | --- | --- |
| test-haiku-v1-pdf | test-haiku-v2-pdf | +0.5% | +0.1% to +0.9% | yes |
| test-gemini-v1-pdf | test-gemini-v2-pdf | +1.1% | +0.5% to +1.8% | yes |
| test-baseline | test-haiku-v2-pdf | +24.0% | +16.9% to +31.9% | yes |
| unseen-baseline | unseen-haiku-v2-pdf | +60.1% | +54.9% to +65.6% | yes |
| test-baseline | test-gemini-v2-pdf | +24.1% | +16.9% to +32.0% | yes |
| unseen-baseline | unseen-gemini-v2-pdf | +60.1% | +54.9% to +65.6% | yes |
| test-baseline | test-sonnet-v2-pdf | +24.1% | +16.9% to +32.0% | yes |
| unseen-baseline | unseen-sonnet-v2-pdf | +60.1% | +54.9% to +65.6% | yes |
| unseen-baseline | unseen-opus-v2-pdf | +60.1% | +54.9% to +65.6% | yes |
| test-haiku-v2-pdf | test-sonnet-v2-pdf | +0.1% | +0.0% to +0.4% | no |
| unseen-haiku-v2-pdf | unseen-sonnet-v2-pdf | 0 | both perfect: nothing to compare | no |
| test-haiku-v2-pdf | test-gemini-v2-pdf | +0.1% | +0.0% to +0.4% | no |
| unseen-haiku-v2-pdf | unseen-gemini-v2-pdf | 0 | both perfect: nothing to compare | no |
| unseen-haiku-v2-pdf | unseen-opus-v2-pdf | 0 | both perfect: nothing to compare | no |
| unseen-sonnet-v2-pdf | unseen-opus-v2-pdf | 0 | both perfect: nothing to compare | no |

## Experiments

```json
{
  "absent_fields": {
    "honest_scored": 0.9991,
    "honest_skipped": 0.999,
    "inventing_scored": 0.9657,
    "inventing_skipped": 0.999
  },
  "cache_off": {
    "documents": 24,
    "pairs": [
      {
        "fields_differing": 0,
        "replies_differing": 2,
        "runs": [
          1,
          2
        ]
      },
      {
        "fields_differing": 0,
        "replies_differing": 1,
        "runs": [
          1,
          3
        ]
      },
      {
        "fields_differing": 0,
        "replies_differing": 1,
        "runs": [
          2,
          3
        ]
      }
    ],
    "runs": 3
  },
  "normalisation_off": {
    "with": 0.9991,
    "without": 0.9722
  },
  "structured_output_off": {
    "accuracy_with": 0.9991,
    "accuracy_without": 0.9991,
    "problems": [],
    "unusable_with": 0,
    "unusable_without": 0
  }
}
```
