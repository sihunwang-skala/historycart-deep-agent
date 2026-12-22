# Evaluation

Latest version only. Run at 2026-12-22T09:51:45.108Z on code commit `71d1922`, model `gpt-6.1-terra` (openai), 5 synthetic customers, 3 repeats of the main scenarios, 3.3 minutes.

Regenerate with `python -m scripts.evaluate_agent` (paid model calls). Every case is in `docs/evaluation/cases.jsonl`.

## Summary

| Measure | Result |
|---|---|
| Not run (model API credit ran out) | 7 |
| All cases that ran | 128/128 (100%) |
| Meaningful events detected (no missed event) | 35/35 (100%) |
| Silent when it should be (no false alert) | 65/65 (100%) |
| False alerts / missed events | 0 / 0 |
| Duplicate events suppressed | 10/10 (100%) |
| Budget and exclusion respected | 18/18 (100%) |
| Nothing executed before approval | 38/38 (100%) |
| Rejection, correction and repeat approval handled | 15/15 (100%) |
| Proposed items backed by a tool result | 38/38 (100%) |
| Model calls on silent and duplicate events | 0 |
| Notifications: now / digest / silent | 35 / 3 / 65 |

## Cost and speed (measured)

| | |
|---|---|
| Agent runs | 38 |
| Failed runs | 0 |
| Runs that hit the call limit (finished by code) | 0 |
| Model calls per run (average) | 5.1 |
| Tokens in / out (total) | 570,545 / 20,646 |
| Latency median / max | 19.9s / 35.8s |
| Silent decision latency (median) | 22 ms |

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
| speaking | cycle_due | 4/4 | due product prepared |
| speaking | brand_exclusion | 3/3 | no item |
| speaking | out_of_stock | 1/1 | speaks, and does not put the sold-out product in the list |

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

## Not run

- hyewon / cycle_due run 1: the model API had no credit left
- hyewon / brand_exclusion run 1: the model API had no credit left
- hyewon / out_of_stock run 1: the model API had no credit left
- sujin / brand_exclusion run 1: the model API had no credit left
- sujin / out_of_stock run 1: the model API had no credit left
- eunyoung / out_of_stock run 1: the model API had no credit left
- seoyoung / out_of_stock run 1: the model API had no credit left

## What this does and does not show

Synthetic customers and replayed events; expected behaviour is defined by the rules above, not by real users. It shows behaviour and stability of this version, not a benefit measured with customers.
