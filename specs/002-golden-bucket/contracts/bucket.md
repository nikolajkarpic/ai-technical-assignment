# Contract: Golden Bucket

`assistant/golden/bucket.py` is the only part that knows how examples are stored and found.

```python
class Bucket:
    def __init__(self, settings: Settings, embedder: Embedder | None = None): ...
    problems: list[str]                                  # damaged trios, for the setup check

    async def find(self, question: str) -> Search: ...   # masked question. Never raises, except when cancelled

class Search(BaseModel):
    method: Literal["meaning", "words", "none"]
    matches: list[Match]       # at most `max_examples`, best first, all above the minimum
    closest: Match | None      # also when it is below the minimum
```

- `find` ends within `examples_timeout_s` (2 seconds). If the embedding model fails, words are used, and the next
  questions within a minute go to words directly.
- Only the trios' questions and the masked question are sent to the embedding model.
- `Bucket` does not know users or brands. It holds no results, so every user may use every approved trio.

## Settings

| Setting | Default |
|---|---|
| `USE_GOLDEN_BUCKET` | `true` |
| `MAX_EXAMPLES` | 3 |
| `MIN_SIMILARITY` | 0.74 |
| `MIN_WORD_SIMILARITY` | set in T007 |
| `EMBEDDING_MODEL` | `gemini-embedding-2` |

## Commands

| Command | Shows |
|---|---|
| `python -m assistant gaps` | Questions without an example, newest first |
| `python -m assistant trace <code>` | The examples used for an answer |
| `python -m evals <set> --compare` | The same cases with and without the bucket, side by side |
