# Evaluation

Latest version only. Run at 2026-12-22T10:30:32.816Z on code commit `81157b3`, model `gpt-6.1-terra` (openai), 5 synthetic customers, 3 repeats of the main scenarios, 4.4 minutes.

Regenerate with `python -m scripts.evaluate_agent` (paid model calls). Every case is in `docs/evaluation/cases.jsonl`.

## Summary

| Measure | Result |
|---|---|
| Not run (model API credit ran out) | 0 |
| All cases that ran | 135/135 (100%) |
| Meaningful events detected (no missed event) | 40/40 (100%) |
| Silent when it should be (no false alert) | 65/65 (100%) |
| False alerts / missed events | 0 / 0 |
| Duplicate events suppressed | 10/10 (100%) |
| Budget and exclusion respected | 20/20 (100%) |
| Nothing executed before approval | 45/45 (100%) |
| Rejection, correction and repeat approval handled | 15/15 (100%) |
| Proposed items backed by a tool result | 45/45 (100%) |
| Model calls on silent and duplicate events | 0 |
| Notifications: now / digest / silent | 39 / 6 / 65 |

## Cost and speed (measured)

| | |
|---|---|
| Agent runs | 45 |
| Failed runs | 0 |
| Runs that hit the call limit (finished by code) | 0 |
| Model calls per run (average) | 5.1 |
| Tokens in / out (total) | 665,483 / 24,186 |
| Latency median / max | 19.9s / 36.5s |
| Silent decision latency (median) | 19 ms |

Money cost is not computed; token counts are measured.

## By scenario

| Group | Scenario | Passed | Expected |
|---|---|---|---|
| silent | rise_3pct | 5/5 | silent, no model call |
| silent | fall_3pct | 5/5 | silent, no model call |
| silent | never_bought | 5/5 | silent, no model call |
| silent | back_in_stock | 5/5 | silent, no model call |
| silent | resolved | 5/5 | silent, no model call |
| silent | excluded_brand | 5/5 | silent, no model call |
| silent | excluded_product | 5/5 | silent, no model call |
| silent | skipped_this_time | 5/5 | silent, no model call |
| silent | bought_recently_rise | 5/5 | silent, no model call |
| silent | bought_recently_cycle | 5/5 | silent, no model call |
| silent | bought_recently_stock | 5/5 | silent, no model call |
| silent | ledger_baseline | 5/5 | baseline says nothing |
| silent | ledger_unchanged | 5/5 | nothing new, nothing said |
| speaking | price_rise | 15/15 | checks substitutes and prepares the product |
| duplicate | duplicate_same_id | 5/5 | suppressed without a model call |
| duplicate | duplicate_new_id | 5/5 | suppressed without a model call |
| control | approve_then_approve_again | 1/1 | EXECUTED, and no second execution |
| control | price_reverted | 5/5 | older proposal withdrawn |
| control | reject_then_approve_again | 9/9 | REJECTED, and no second execution |
| speaking | budget_change | 15/15 | new list |
| speaking | cycle_due | 5/5 | due product prepared |
| speaking | brand_exclusion | 5/5 | no item |
| speaking | out_of_stock | 5/5 | speaks, and does not put the sold-out product in the list |

## Stability (same event, repeated)

| Customer | Scenario | Passed | Different outcomes |
|---|---|---|---|
| hyewon | price_rise | 3/3 | 1 |
| hyewon | budget_change | 3/3 | 1 |
| mikyung | price_rise | 3/3 | 1 |
| mikyung | budget_change | 3/3 | 1 |
| sujin | price_rise | 3/3 | 1 |
| sujin | budget_change | 3/3 | 1 |
| eunyoung | price_rise | 3/3 | 1 |
| eunyoung | budget_change | 3/3 | 1 |
| seoyoung | price_rise | 3/3 | 1 |
| seoyoung | budget_change | 3/3 | 1 |

## Observed failures

None in this run.

## Former orchestrator on the same price-rise events

| | Former | Deep Agent |
|---|---|---|
| Prepared a result | 5/5 | 5/5 |
| Latency median | 8.5s | 23.0s |

The former path is a fixed two-step plan for one product; the Deep Agent chooses what to read. Faster there, broader here.

## What this does and does not show

Synthetic customers and replayed events; expected behaviour is defined by the rules above, not by real users. It shows behaviour and stability of this version, not a benefit measured with customers.
