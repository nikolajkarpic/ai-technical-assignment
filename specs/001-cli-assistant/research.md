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

- **Decision**: patterns for emails, phone numbers, addresses and coordinates. Names are found with word
  lists (first names, surnames, places, brands, product words, everyday words) and the words around them.
- **Rationale**: the first version used spaCy. On 80 combinations of new names and sentences it hid 69
  capitalised and 13 lowercase names. The word lists hid 75 and 75, and all 80 after one rule was corrected for a name they
  had missed. With 3,672 generated sentences with European full names, 12 names were missed. They also
  gave fewer false alarms on product names and places, and load in about 0.03 s.
- **Session repair**: a masked word that later appears in a query result cannot be a customer's name, because
  those columns are removed. The output check then accepts it (`note_public`).
- **Limit**: some names are still missed, such as a surname that is also a place or brand after an unusual
  first name, and lowercase names made of everyday words ("rose garcia").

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
