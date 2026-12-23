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

- **Decision**: `gemini-embedding-2` with a minimum similarity (0.74 at first, 0.76 since T007), and words as the backup.
- **Why**: the only setting where one limit separates all matches from all unrelated questions.
- **Limit of this result**: the gap is narrow (0.73 to 0.75) and the set is small and was written by us. The limit is a
  setting, and it is measured again with the finished trios (T007).

To widen the gap, each trio also lists two or three other ways to ask its question. A trio's similarity is that of its
closest wording. This helps the search by words even more.

## Measured again with the finished trios (T007)

Each trio now has three or four wordings. The limits were set with the 44 questions in `evals/cases/example_search.toml`,
then checked with 24 new questions that were not used to set them.

| | By meaning, limit 0.76 | By words, limit 0.55 |
|---|---|---|
| Questions with a trio, known | 24 of 24 right | 13 of 36 right for both together, |
| Questions with a trio, new | 10 of 12 right, 2 found nothing | the others found nothing |
| Questions without a trio that got one | 1 of 20 known, 2 of 12 new | 0 of 32 |

- The two misses were very short or unusual: "Average basket in Washington versus Oregon this year" and "Put items 77
  and 78 side by side for 2025". They are answered without an example.
- The three extra matches were related: "What was revenue last month?" and "How do you calculate revenue?" found monthly
  revenue, and "Which brands sell best in 2025?" found the comparison of two products. A trio is reference only, so this
  does no harm. The first two are not in the evaluation set, because using the trio there is not wrong.
- The search by words is strict on purpose: as a backup, no example is better than a wrong one. After the code review,
  one word in common is never enough, because "How many customers do we have?" found the top customers. Of the 24 known
  questions with a trio, 11 instead of 12 are still found by words. The 12 new ones were not measured again.
- The free Gemini tier limits embeddings per minute, and each text counts. One question needs one, the first one 25. An
  evaluation run therefore shares one bucket.

## Calling the embedding model

- **Decision**: PydanticAI's `Embedder` with `GoogleEmbeddingModel`.
- **Why**: already installed, with the same provider, error types and test model as the rest of the code.
- **Alternatives**: calling `google-genai` directly works too, but adds a second way of handling errors.

## Where the examples go in the model input

- **Decision**: a block of the agent's instructions for this question, after the user's role and before the
  conversation, as `docs/prompts.md` describes. Marked as reference, with the shared definitions named as stronger.
- **Why**: it does not become part of the stored conversation, so old examples do not pile up or cost tokens later.
- **Alternatives**: adding them to the user's message stores them in the history.
