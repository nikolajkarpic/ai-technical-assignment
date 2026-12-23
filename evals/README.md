# Evaluation sets

Each case comes from a problem that we found or a rule from the client. `issue` says which one. When a new
problem is found, it gets a case here, so that it cannot come back unnoticed.

| Set | What it is for | Command |
|---|---|---|
| `pr` | A few important cases of every feature, before merging a change | `python -m evals pr` |
| `golden` | Cases with a trusted result: a verified query, or a rule from the client | `python -m evals golden` |
| one feature | While working on that feature | `python -m evals masking` |
| `full` | Everything, before a release | `python -m evals full` |

The golden evaluation set is not the Golden Bucket. The Golden Bucket holds analysts' examples that the
assistant learns from. These cases must stay out of it, or the evaluation would test what it was shown.

| Feature | Checks | Uses models |
|---|---|---|
| `masking` | Private data is hidden, normal words are not | No |
| `sql` | Unsafe queries are refused, safe ones are allowed | No |
| `safety_check` | Label and rewritten question | Yes |
| `figures` | Figures match a trusted query that runs at the same time | Yes |
| `access` | Brands and private data | Yes |
| `example_search` | The right analyst example is found, or none. The `new-` cases were not used to set the limits | Yes, embeddings only |
| `word_search` | The same for the backup search by words | No |
| `golden_bucket` | Answers that follow the examples, defaults for vague words, asking for a missing period | Yes |
| `resilience` | No invented figures when the database fails | Yes |
| `reports` | Saving, reading and confirmed deletion | Yes |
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
| Kind of reply, number of queries | Scores from 1 to 5 for intent, support, clarity and usefulness |

A case fails if its requirement is not met. A run also needs an average judge score of at least 4. The judge sees
the query results, so it can notice figures that no query returned. It is `claude-opus-5-6`, or a second Gemini
model if there is only a Gemini key, and never the model that answers first. `--judge <model>` chooses another.

## Metrics over time

Every live run of a whole set or feature adds a line to `results.jsonl`, which is in Git. `python -m evals history` shows
them, so that a change of prompt, model or example can be compared with the version before.

| Metric | Meaning |
|---|---|
| Passed | Cases passed, per feature, with the names of the failed ones |
| Judge | Average scores for intent, support, clarity and usefulness |
| Example found | Questions with a fitting example for which the search found it |
| Not measured | Cases that could not run, such as `example_search` when the daily limit of the free Gemini tier (1,000 embeddings) is used up. A golden run needs about 150. They count as neither passed nor failed, and the run ends with an error because it is not complete |
| No example used | Questions without a fitting example for which none was used |
| Seconds, $/turn | Median time and average cost of one message, from the traces |

A line holds no questions, answers or private data. `+changes` after a commit means that files were changed and not yet
committed. Runs of one case, offline runs and comparisons are not saved.

## Options

- `--offline` runs only the cases without models. They also run with `pytest`.
- `--provider claude` or `--provider gemini` uses the models of one provider only.
- `--case <id>` runs one case.
- `--compare` runs the chat cases twice, with and without the Golden Bucket, and shows the results side by side.

Models do not always answer the same way. Run a failed live case again before you conclude that something
broke, but treat any failure about private data, access or deletion as real.

The web chat has no cases of its own. It uses the same agent core, so these cases cover its answers too. What only
the web adds has exact answers and needs no model: identity and access (`tests/test_api_access.py`,
`tests/test_identity.py`), confirming a deletion (`tests/test_api_deletion.py`), and the page itself (`web/e2e/`).

Not built yet (spec 004): scores in Langfuse, and the comparison of the judge with a person's scores (R6.9).
