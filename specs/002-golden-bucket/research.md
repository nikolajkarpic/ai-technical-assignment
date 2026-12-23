# Research: Golden Bucket

## Search method, measured on 2026-12-23

Six sample questions, 12 differently worded versions of them, and 12 unrelated questions. "Similarity" is the cosine
similarity to the closest sample question.

| Method | Right example first | Lowest match | Highest unrelated | Time per question |
|---|---|---|---|---|
| **`gemini-embedding-2`**, 768 numbers | **12 of 12** | **0.75** | **0.73** | 0.3 s |
| `gemini-embedding-001`, default task | 12 of 12 | 0.66 | 0.73 | 0.5 s |
| `gemini-embedding-001`, similarity task | 12 of 12 | 0.87 | 0.87 | 0.3 s |
| Words in common | 9 of 12 | 0.00 | 0.50 | no request |

- **Decision**: `gemini-embedding-2` with a minimum similarity of 0.74, and words as the backup.
- **Why**: the only setting where one limit separates all matches from all unrelated questions.
- **Limit of this result**: the gap is narrow (0.73 to 0.75) and the set is small and was written by us. The limit is a
  setting, and it is measured again with the finished trios (T007).

To widen the gap, each trio also lists two or three other ways to ask its question. A trio's similarity is that of its
closest wording. This helps the search by words even more.

## Calling the embedding model

- **Decision**: PydanticAI's `Embedder` with `GoogleEmbeddingModel`.
- **Why**: already installed, with the same provider, error types and test model as the rest of the code.
- **Alternatives**: calling `google-genai` directly works too, but adds a second way of handling errors.

## Where the examples go in the model input

- **Decision**: a block of the agent's instructions for this question, after the user's role and before the
  conversation, as `docs/prompts.md` describes. Marked as reference, with the shared definitions named as stronger.
- **Why**: it does not become part of the stored conversation, so old examples do not pile up or cost tokens later.
- **Alternatives**: adding them to the user's message stores them in the history.
