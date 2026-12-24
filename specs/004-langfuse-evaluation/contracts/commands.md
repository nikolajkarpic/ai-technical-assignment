# Commands and settings

## Assistant

| Command | Does |
|---|---|
| `python -m assistant langfuse` | Creates `.env.langfuse` if it is missing, starts Langfuse, prints its address and login |
| `python -m assistant langfuse --stop` | Stops it. Its data stays |

| Setting | Meaning |
|---|---|
| `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Where traces go. If one is missing, nothing is sent |

## Evaluation

| Command | Does |
|---|---|
| `python -m evals <set>` | Runs with Claude. Ends with the rules and passed, failed or incomplete |
| `--provider gemini` | Runs with Gemini, including the search by meaning |
| `--compare` | Two runs, with and without the Golden Bucket |
| `python -m evals review` | Shows the 20 answers one at a time and asks for your judgment. Can be interrupted |
| `python -m evals agreement` | Lets the judge answer the same 20 and compares. `--judge <model>` for another judge |

Exit codes: 0 for passed or incomplete, 1 for failed.

## Sender (assistant/tracing/export.py)

- `build_sender(settings) -> Sender | None`
- `Sender.send(record, extra=None)`: returns at once, never raises
- `Sender.close(timeout_s=3) -> bool`
