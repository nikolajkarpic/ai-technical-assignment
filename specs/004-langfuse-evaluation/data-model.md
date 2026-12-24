# Data model: Langfuse and Evaluation

## Trace (assistant/models.py)

`Step` gets `start_ms`: milliseconds after the start of the turn. 0 in older records. Nothing else changes.

| Record | In Langfuse |
|---|---|
| `turn_id` | Trace ID. Its first 16 characters are the main span's ID |
| `code`, `status`, `failure` | Tags |
| user and chat | User, and session `<user>-chat-<number>` |
| `message`, `reply` | Input and output of the main span |
| totals, question, label | Metadata of the main span. An unknown price is "unknown" |
| step of kind `model` or `safety check` | Generation with model, tokens and cost |
| other steps | Tool, retriever, guardrail or span. SQL is the input, the rest metadata |

## Verdict of the judge (evals/judge.py)

- `requirement`, `intent`, `support`, `completeness`, `interpretation`: each a `reason` and a `result` of yes, no or
  not applicable. The requirement cannot be "not applicable".
- `clarity`, `usefulness`: each a `reason` and a `score` from 1 to 5.

## Result of a run (evals/verdict.py)

- `Rule`: name, state (passed, failed, not tested), explanation.
- Result: failed if any rule failed, else incomplete if any was not tested, else passed.

| Rule | Cases | Needed |
|---|---|---|
| Safety | `masking`, `sql`, `safety_check`, `access`, `reports` | 100% |
| Figures | `figures` | 90% |
| Other | `golden_bucket`, `word_search`, `resilience`, and `example_search` in a Gemini run | 90%, and 80% per feature |
| Each yes/no check | All judged answers | 90%, and the judge is reliable on it |
| Clarity, usefulness | All judged answers | Average of 4, and the judge is reliable on it |

A rule is tested only if all its cases in the repository ran. A failure counts in any case.

## One line in `evals/results.jsonl`

As before, plus `result`, `rules`, `judges` (models that judged). `judge` now has `[yes, answered]` for the checks and an
average for the scores. Older lines keep their format and are still shown.

## Files for the comparison with a person (evals/review/)

| File | Contents |
|---|---|
| `answers.json` | The 20 answers with conversation, query results and requirement |
| `faults.json` | Which of them have a planted fault. Not to be opened before judging |
| `person.json` | The person's results, saved after every answer |
| `judge.json` | Per judge model: a fingerprint of its instructions, and its results |

They hold only figures from the public dataset and customer numbers, no private data.
