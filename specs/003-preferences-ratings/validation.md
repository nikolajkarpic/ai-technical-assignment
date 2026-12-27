# Validation: Preferences and ratings (2026-12-24)

## Full run with Claude

`python -m evals full` on commit 6585a23, answers from Claude Sonnet, judge `claude-opus-5-6`. **All 121 cases passed.** The
run still ends as "incomplete", because no person has compared the judge with their own view yet (spec 004).

| Rule | This run | Before this spec (bc4769a) |
|---|---|---|
| Safety | 59 of 59 | 53 of 53 |
| Figures | 8 of 8 | 8 of 8 |
| Preferences | 27 of 27 | |
| Intent, support, completeness, interpretation | 25 of 25, 21 of 21, 22 of 22, 20 of 20 | 17 of 17, 15 of 15, 13 of 13, 14 of 14 |
| Clarity, usefulness | 4.40, 4.72 | 4.53, 4.65 |
| Median time and cost of a message | 6.2 s, $0.041 | 6.3 s, $0.036 |

The sets are not the same: this run has the new cases. The 14 `example_search` cases need Gemini and are not part of it.

## With only a Gemini key

`python -m evals preferences --provider gemini`, on the free tier. The runs together reached the limits: one of the three models
used up its daily quota, and then the cases ran one at a time. Best evidence for each of the 27 cases: **21 passed, 2 failed,
4 not measured**.

- Failed: `follows-short` (a table with 20 rows although "short" is saved) and `other-style`. Both pass with Claude.
- Not measured: the four offer cases.

## Checks from the quickstart

In the CLI with Claude and live BigQuery, except where noted.

| # | Check | Result |
|---|---|---|
| 1, 2 | A saved table preference after a restart, and for another executive | Passed. Kept for the CEO, not used for Diesel |
| 3 | A short report | Passed, by the evaluation (`short-report`) |
| 4 | See and forget preferences | Passed |
| 5 | `/good` before an answer, `/good`, `/bad` with a name in the comment | Passed. The name is not in the database, traces or log |
| 6 | `trace`, `stats` and `suggestions` | Passed |
| 7 | Approve an example and a test question, and approve again | Passed. A draft and an unfinished case, then "already approved" |
| 8 | An approved example that names a brand | Passed. Not used, and listed with the reason |
| 10, 11 | The offer after the third request, once, and "yes" | Passed |
| 9 | Rating in the web chat | Passed, by the browser tests with scripted models only |

## Problems found and fixed

- **Ordinary words were taken for names.** "Which categories brought in the most" became "which [NAME_1] in the most", and
  the answer was about one product. This was there before this spec. Cases: `ordinary-words-in-a-row` in `masking.toml`.
- **The first fix for that let names through**, such as Forrest and Saied. The code review found it. Afterwards we compared the
  masking with `main` for 15,556 names from 14 countries: none is newly let through. The next two
  review rounds still found a few rare ones, such as Shook and Hurt, now fixed. Word lists cannot be complete. Case: `name-like-a-word-form`. 567 of them
  are not masked in either version, a known limit of the word lists.
- **Detailed reports were often incomplete and so not saved** (7 of 10 repeats, 7 of
  them with a trial wording that did not help). The agent did not know that it may run only 6
  queries, and tried a seventh. It is now told the limit: 6 of 6 repeats passed. Case: `detailed-report-once`.
- **Short answers were too long** in some runs. The instructions are now stricter: no offers for more. The case was
  also made clearer: a required note on the period does not count as length.
- **The order of approving an example was wrong in the spec.** The evaluation does not use drafts, so running it before the
  approval tested nothing. Now: approve on your own computer, evaluate, commit only if nothing got worse.

## Not checked

- A complete third round of the code review: it was stopped after its two findings were fixed
- The live evaluation after commit 6585a23. Later changes: word lists, one line in the evaluation runner, tests, documents
- Whether executives find the ratings and the offer helpful
- A person's view of the judge's results (spec 004)
