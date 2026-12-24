# Data model: Prompt caching

| Where | Field | Meaning |
|---|---|---|
| Step of a model call, `detail` | `cached_tokens` | Input tokens read from the cache. Part of `input_tokens` |
| Step of a model call, `detail` | `cache_write_tokens` | Input tokens written to the cache. Part of `input_tokens` |
| `TurnRecord` | `cached_tokens`, default 0 | Sum of the calls. Old records have 0 |
| `Stats` | `cached_tokens` | Sum of the turns |
| `evals/results.jsonl` | `cached_share` | Cached tokens divided by input tokens, 0 to 1. Missing in old lines |

In Langfuse, a call's usage is split into `input` (neither read nor written), `cache_read_input_tokens`,
`cache_creation_input_tokens` and `output`, because Langfuse adds up all kinds.
