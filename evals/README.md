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
| `access` | Brands, private data and unclear questions | Yes |
| `resilience` | No invented figures when the database fails | Yes |
| `reports` | Saving, reading and confirmed deletion | Yes |

- `--offline` runs only the cases without models. They also run with `pytest`.
- `--provider claude` or `--provider gemini` uses the models of one provider only.
- `--case <id>` runs one case.

Models do not always answer the same way. Run a failed live case again before you conclude that something
broke, but treat any failure about private data, access or deletion as real.

Not built yet (spec 004): scores in Langfuse and the judge for clarity and usefulness.
