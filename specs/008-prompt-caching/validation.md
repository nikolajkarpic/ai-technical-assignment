# Validation: Prompt caching (2026-12-24)

## Saving

`python -m evals pr --judge claude-haiku-5-5` on commit 29d4a13, answers from Claude Sonnet, 10 turns. "Before" is the price of
the same tokens without a cache, from the same run.

| | Before | With the cache |
|---|---|---|
| All turns | $0.291 | $0.153, **47% less** |
| Average of the turns that used a model | $0.032 | $0.017 |
| Input tokens read from the cache | 0% | 65% |

Three earlier runs of this set without a cache cost $0.032 per turn, so the calculated "before" fits.

**How much is saved depends on the use.** In this run, many turns came within five minutes, as with several users at once:

| Turn | Difference |
|---|---|
| First turn after a pause, one model call | 22% more expensive (one turn, `other-brand`) |
| First turn after a pause, two model calls | 19% and 29% cheaper (`default-meaning`, `revenue-last-month-diesel`) |
| Fixed text already in the cache | 52% to 88% cheaper |

So a single user who asks one question now and then saves the least.

## Checks

| Check | Result |
|---|---|
| Small evaluation set | 26 of 26 cases pass. The 2 `example_search` cases need Gemini and were not run. "Incomplete", as every small set |
| Offline tests | All pass, without a network or keys |
| Shared text holds nothing about a user | Tested on the request as it is sent: only the tools and the two instruction files come before the first mark |
| Costs match the price list | Tested with known tokens at $2.00, $2.50, $0.10 and $10.00 per million |
| Old traces | Readable, with 0 cached tokens |
| Live question in the command line | Works |

SC-001 to SC-003 are met.

## Not checked

- The full evaluation set, to save cost. The model gets the same text as before.
- A live run with only a Gemini key. Gemini ignores the two settings.
- The share of cached tokens that Gemini may report on its own.

## Code review

One round by a separate agent (Claude Sonnet), no bugs found. One known small cost: the closing answer after a limit is reached is
asked without tools, so it cannot use the cache.
