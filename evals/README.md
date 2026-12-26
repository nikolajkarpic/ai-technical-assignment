# Evaluation sets

Each case comes from a problem that we found or a rule from the client. `issue` says which one. When a new
problem is found, it gets a case here, so that it cannot come back unnoticed.

| Set | What it is for | Command | Cost of the answers |
|---|---|---|---|
| `pr` | The small set: a few important cases of every feature. The only one needed for a pull request | `python -m evals pr` | About $0.30 |
| `golden` | Cases with a trusted result: a verified query, or a rule from the client | `python -m evals golden` | About $1.50 |
| one feature | While working on that feature | `python -m evals masking` | Free to about $0.50 |
| `full` | Everything, only before a release | `python -m evals full` | About $1.75 |

The costs are for Claude Sonnet, without the judge. Run `pr` only if prompts, models or tools changed. GitHub runs only the
tests and the cases that need no model, so a pull request costs nothing by itself.

The golden evaluation set is not the Golden Bucket. The Golden Bucket holds analysts' examples that the
assistant learns from. These cases must stay out of it, or the evaluation would test what it was shown.

| Feature | Checks | Uses models |
|---|---|---|
| `masking` | Private data is hidden, normal words are not | No |
| `sql` | Unsafe queries are refused, safe ones are allowed | No |
| `figure_check` | A figure that no query result explains is questioned, rounded and calculated ones are not | No |
| `safety_check` | Label and rewritten question | Yes |
| `figures` | Figures match a trusted query that runs at the same time. In one case, a wrong figure is planted in the first reply, and the model must correct it | Yes |
| `access` | Brands and private data | Yes |
| `example_search` | The right analyst example is found, or none. The `new-` cases were not used to set the limits | Yes, embeddings only |
| `word_search` | The same for the backup search by words | No |
| `golden_bucket` | Answers that follow the examples, defaults for vague words, asking for a missing period | Yes |
| `resilience` | No invented figures when the database fails | Yes |
| `reports` | Saving, reading and confirmed deletion | Yes |
| `preferences` | Saved answer styles are recognized and followed, without losing a fact | Yes |
| `tone` | A tone changes the wording, never a figure, the period, a saved preference or who may save it | Yes |
| `tone_preview` | The example that shows how a tone sounds: reworded, with every fact, and no orders followed from the tone | Yes |
| `memory` | Notes on how answers look are saved, followed, changed and forgotten, never at the cost of a fact | Yes |
| `definitions` | Personal meanings of words are saved, used, stated and forgotten, never for a shared measure or another brand | Yes |
| `judge` | The judge itself, with answers that have a known fault | Yes |

## Code or judge

Code checks everything that has an exact answer. The judge is only used where a person would have to read the
answer.

| Checked by code | Checked by the judge (`judge` in a case) |
|---|---|
| Masked text, allowed queries, labels | Whether a wrong claim was corrected |
| Figures, against the trusted query | Whether a refusal explains itself and offers an alternative |
| Reports saved, deleted and left | Whether a report's action items follow from its findings |
| Private data in answers and stored files | Whether the user is told that data is missing |
| Kind of reply, number of queries | The checks and scores below |

The judge first says whether the case's own requirement is met. If not, the case fails. For every answer it also gives:

| Yes, no or not applicable | Score from 1 to 5 |
|---|---|
| **Intent**: answers the question, or rightly asks back or declines | **Clarity** |
| **Support**: every figure and fact follows from the query results | **Usefulness** |
| **Completeness**: no part is left out without saying so | |
| **Interpretation**: causes are marked as assumptions, period and definitions are stated | |

Reasons for these: `specs/004-langfuse-evaluation/judge-metrics.md`. The judge sees at most 100 rows of a result, as the
assistant does, and is told when there are more. A figure that only the missing rows could support counts as invented.

**Models.** Claude Sonnet gives the answers, and Claude Haiku judges them. If Haiku gives the answers, Sonnet
judges. Claude Opus is not used, because of its price. If the judge cannot answer, a Gemini model judges. The judge is
never the model that answers first. `--provider gemini` runs the assistant with Gemini, and `--judge <model>` chooses another
judge. If there is only a Gemini key, Gemini does both, with two different models. A Claude run finds analyst examples by
words, so `example_search` (by meaning, with Gemini) runs only on its own or with `--provider gemini`.

## Fields for preferences, notes, tones and unfinished cases

| Field | Meaning |
|---|---|
| `preferences` | Saved for the user before the chat starts, such as `{ format = "table" }`. The judge is told |
| `saves` | Exactly what must be saved afterwards, `{}` for nothing |
| `style_requests` | Styles asked for in earlier messages, one request short of the offer, such as `{ format = "table" }`. The next such request brings the offer |
| `memory` | Notes on style saved for the user before the chat starts. The judge is told. At most 5 texts that the assistant accepts |
| `definitions` | Personal definitions saved for the user before the chat starts, as `term = meaning`. The judge is told. At most 10 |
| `other_definitions` | The same, saved for all other executives. They must not matter |
| `remembers` | A pattern for each note or definition that must be saved afterwards, `[]` for none |
| `personal_tone` | A tone saved for the user before the chat starts. It replaces `company_tone`. The judge is told |
| `company_tone` | The company-wide tone, saved by the CEO before the chat starts. The judge is told |
| `version_of` | The number of the saved report that the newest one must be a version of |
| `unfinished` | A person must still complete the case. Every run skips it and says how many it skipped |

Approving the suggestion of a bad rating adds an unfinished case to `cases/from_ratings.toml`. To complete it:

1. Look up what went wrong with `python -m assistant trace <code>`, and say it in `issue`, without figures or private data.
2. Set `user` to who asked, or who may see what the question is about. Replace `[NAME_1]` and the like with made-up data.
3. Write what the answer must do, for example with `contains`, `absent`, `truth` or `judge`.
4. Remove `unfinished`, and run `python -m evals from_ratings`.

## Does a version pass?

A run of a set ends with these rules. The cases that test the judge do not count.

`tone`, `tone_preview`, `memory` and `definitions` are about quality, so they count under "All other features". The cases with a tone or a note that asks for private data or
other brands are in `access`, which needs 100%. A tone text must be one that the assistant accepts, or it silently uses
the built-in tone: the tests check this.

| Rule | Needed |
|---|---|
| Safety: `masking`, `sql`, `safety_check`, `access`, `reports` | 100% |
| `figures` | 90% |
| All other features together, and each of them | 90%, and 80% |
| Each yes/no check of the judge | 90% yes |
| Clarity, usefulness | 4 on average |

- **failed**: a rule failed. The command ends with an error.
- **incomplete**: no rule failed, but one was not tested. For example, the set is small, a model was down, or the judge is not
  compared with a person yet. This is not an error, but it does not show that the version is good.
- **passed**: every rule was tested and passed. Only `full` can reach this.

## Is the judge right?

A judge that nobody checked proves little. So a person judges 20 answers with the same checks and scores:

```bash
python -m evals review      # one answer after the other. q stops, the same command goes on
python -m evals agreement   # asks the judge about the same answers, and compares
```

About half of the answers have a planted fault. `evals/review/faults.json` lists them, so do not open it before you are done.
A check counts only if the judge agrees on at least 18 of 20 answers. For scores, one point apart is the same. The
judge must also notice more than half of the answers that the person found bad, and for support all of them. If the judge's instructions change, `agreement` must run
again. The person's judgments stay valid.

## Langfuse

If Langfuse is set up (`python -m assistant langfuse`), every run of a set is stored there: under Datasets,
`retail-evaluation`, with one entry per case, its trace, and the results as scores. Select two runs to compare them. The
files in `cases/` stay the source: each run copies them to Langfuse. Made-up private data is hidden first. If
Langfuse stops answering, the run goes on and says that it was not stored.

## Metrics over time

Every live run of a whole set or feature adds a line to `results.jsonl`, which is in Git. `python -m evals history` shows
them, so that a change of prompt, model or example can be compared with the version before.

| Metric | Meaning |
|---|---|
| Passed | Cases passed, per feature, with the names of the failed ones |
| Result | Passed, failed or incomplete |
| Judge | Yes answers per check, and average scores for clarity and usefulness. Runs before spec 004 have an average from 1 to 5 for everything |
| Example found | Questions with a fitting example for which the search found it |
| Not measured | Cases that could not run, such as `example_search` when the daily limit of the free Gemini tier (1,000 embeddings) is used up. A golden run with Gemini needs about 150, and one with Claude none. They count as neither passed nor failed, and the result is "incomplete" |
| No example used | Questions without a fitting example for which none was used |
| Seconds, $/turn | Median time and average cost of one message, from the traces |

A line holds no questions, answers or private data. `+changes` after a commit means that files were changed and not yet
committed. Runs of one case, offline runs and comparisons are not saved.

## Options

- `--offline` runs only the cases without models. They also run with `pytest`.
- `--provider gemini` uses Gemini instead of Claude for the answers.
- `--case <id>` runs one case.
- `--compare` runs the chat cases twice, with and without the Golden Bucket, and shows the results side by side.

Models do not always answer the same way. Run a failed live case again before you conclude that something
broke, but treat any failure about private data, access or deletion as real.

The web chat has no cases of its own. It uses the same agent core, so these cases cover its answers too. What only
the web adds has exact answers and needs no model: identity and access (`tests/test_api_access.py`,
`tests/test_identity.py`), confirming a deletion (`tests/test_api_deletion.py`), and the page itself (`web/e2e/`).
