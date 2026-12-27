# Validation: Golden Bucket (2026-12-23)

## Automatic

- All offline tests pass, with no keys and no network.
- `golden_bucket` with Claude: 9 of 9, judge 4.7 of 5.
- The six queries run on the real data for the CEO and for the Diesel manager.

## With and without the bucket (`python -m evals golden --compare`, Claude, one run)

| | With | Without |
|---|---|---|
| Cases passed | 27 of 27 | 26 of 27 |
| Judge: intent | 4.85 | 5.00 |
| Judge: support | 4.77 | 4.62 |
| Judge: clarity | 4.62 | 4.54 |
| Judge: usefulness | 4.69 | 4.46 |

**This does not prove that the examples help.** The differences are small, it is one run, and the case that failed without
examples (`churn-direction`) also failed once with them in a later run. It shows that the bucket does no harm. Real trios
that hold knowledge the shared definitions do not have should make a larger difference. The run was made before the
last fixes below.

## Saved metrics

`python -m evals history` shows all saved runs. The first one (Claude, golden set, `fedf394`): 50 of 50 measured cases passed,
judge 4.73, median 8.2 seconds and $0.04 per message. The 14 `example_search` cases were not measured: the day's free
Gemini limit for embeddings was used up by the measurements for this spec. That line was corrected by hand, because
the script still counted them as wrong. After the second review (`b75d2f1`): 51 of 51, judge 4.62, median 7.0 seconds, again without the search by meaning, so
those answers were made with the search by words. The last valid result of the search is in [research.md](research.md).

## By hand, with only a Gemini key

The daily limits of the larger models were used up, so `gemini-3.5-flash-lite`, the smallest, answered everything.

| # | Check | Result |
|---|---|---|
| 1 | Texas and Ohio in 2025 | Follows the example, figures from new queries |
| 2 | "and in Florida?" | Same example, same period |
| 3, 4 | Best customers in 2025, then "by number of orders" | Total spend, then orders for the same period |
| 5 | Best customers without a period | Asks for the period, after the fix below |
| 6 | Best customers as Diesel manager | Diesel only |
| 7, 9 | Average age | Answered without an example and listed as a gap |
| 8 | Trace | Example, version, similarity and method |
| 10 | Only a Claude key | Words are used, answers work |
| 11 | No trios file | Answers work |

## Problems found and fixed

| Problem | Fix | Guarded by |
|---|---|---|
| The model called 2025 unfinished | The session says which year is the current one | `figures/finished-year` |
| "Last year" became 2025 because the chat was about 2025 | Rule in the safety check's prompt | `safety_check/last-year-is-counted-from-today` |
| Gemini wrote 2005 for 2025 in an answer with right figures | Code rejects years outside the data | `golden_bucket/right-years`, `test_a_year_outside_the_data_is_corrected` |
| Gemini chose a period instead of asking | Clearer rule | `golden_bucket/missing-period`, `missing-period-products` |
| Gemini showed a running total from an example as a share | The example no longer has one | `golden_bucket/share-is-not-a-running-total`, `test_no_running_totals` |
| One word in common was enough to use an example | Needs two | `word_search/one-word-is-not-enough` |
| Gaps from the weaker word search looked like missing examples | The method is stored and shown | `test_gaps` |

## Limits

- The free Gemini tier also limits requests per minute. After three or four quick questions, it needs a pause.
- Without a Gemini key, words find only about half of the examples that meaning finds.
