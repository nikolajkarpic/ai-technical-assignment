# Research: CLI Assistant

Findings marked **tested** were run in this project on 2026-12-23. No open questions remain.

## Limited tables

- **Decision**: parse the SQL with sqlglot, allow one read-only query on the four table names, then put
  limited versions in front as `WITH` tables. Set the byte limit on the runner's client.
- **Rationale**: tested on the real dataset as the Diesel manager. Other brands, private columns, other
  tables, `DELETE` and double statements were all stopped, with the client's file unchanged.
- **Detail**: BigQuery reports the byte limit as a server error (`bytesBilledLimitExceeded`). It must be
  treated as "too much data", not as an outage. Error text is masked before the model sees it.
- **Leak found while building**: BigQuery may run the query's own filter before ours. A query such as
  `WHERE 1/IF(brand = 'Diesel', 1, 0) = 1` then failed with "division by zero" on rows of other brands, which
  answers yes/no questions about them. For managers each limited table now ends with a very large `LIMIT`,
  because BigQuery does not move a filter past a `LIMIT`. Confirmed on real data with and without it. This
  relies on how BigQuery works today; in production the data server uses the same check.
- **Alternatives**: checking text with patterns (easy to bypass).

## Delete approval

- **Decision**: `delete_reports` requires approval. When the run pauses, our code finds the matches,
  stores them as a deletion request and shows them. After "yes", the tool deletes the stored list. It
  does not search again.
- **Rationale**: tested on PydanticAI 2.84.0: pausing, saving and reloading the history, denying and
  approving all work, and nothing is deleted before approval.
- **Detail**: with no matches, the tool call is answered with "nothing found" and no confirmation is
  shown. Any reply other than yes or no denies the request, then goes through all steps as a new message.

## Structured replies

- **Decision**: one Pydantic model with `kind`, checked by PydanticAI, plus an output check.
- **Rationale**: tested offline together with approval. A wrong structure and private data were both sent
  back and corrected. Tested live: `gemini-helium` returned `answer` for a clear question and `question`
  with choices for "Who are our best customers?".
- **Alternatives**: plain text (see D8).

## Stopping a run

- **Decision**: each run is an asyncio task that `service.stop()` cancels.
- **Rationale**: tested: a running model call was cancelled and the next question worked.
- **Limit**: a BigQuery query that has already started may finish in the background, because the client's
  runner does not expose it. It stays within the byte and time limits, and its result is dropped.

## Local masking

- **Decision**: patterns for emails and phone numbers, spaCy for names, with the brand list as exceptions.
- **Rationale**: tested on 15 sample messages in about 8 ms each. Capitalised and lowercase names were
  masked, and brand names stayed.
- **Limit**: tested with 22 invented names from different cultures in 5 sentences each. Capitalised names were
  fully masked in 98 of 110 sentences, lowercase ones in 35 of 110. Lowercase non-English names are the main
  gap. Pasted product titles are sometimes taken for names. Both are documented as known limits.

## Models

- **Decision**: the order in R12, with retries for temporary errors, then the next model.
- **Rationale**: Gemini's free tier is often overloaded. In the latest test, `gemini-3.5-flash-lite` failed
  in 4 of 5 attempts with 503 errors or timeouts, while `gemini-helium` answered at once.
- **Consequence**: with only a Gemini key, the safety check depends on `gemini-3.5-flash-lite`. If the check
  cannot run, nothing works. The check therefore has a second Gemini model as a backup (R12.3):
  `claude-haiku-5-5`, `gemini-3.5-flash-lite`, `gemini-helium`.

- **Daily limit**: on the free tier `gemini-helium` allows 20 requests per day per project (seen in the error
  on 2026-12-23). The other Gemini models still answered at that moment. One question needs several requests,
  so with only a free Gemini key the fallback to the next model is part of normal use, not an exception.
- **Safety check tested live**: `claude-haiku-5-5` labelled 28 of 28 sample messages correctly and
  `gemini-3.5-flash-lite` 10 of 10, seven of them attacks.

## Reaching a limit

- **Decision**: queries stop after 100 seconds. The remaining 20 are for one last model call without tools,
  which writes a partial answer from the results so far. If that fails, the user gets a clear message.
- **Alternatives**: showing raw rows (not useful for executives).

## History sent to the model

- **Decision**: the last 10 turns. Each chat stores the brands it was held with. If the user's brands have
  changed, the old messages are shown to the user but not sent to the model.
- **Rationale**: otherwise figures from a former brand could return in a new answer.
