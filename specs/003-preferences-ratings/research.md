# Research: Preferences and Ratings

## Finding brand names, measured on 2026-12-23

The project's brand list has 2,756 names. Checked against the six sample trios:

| Check | Samples refused | "diesel" in lower case | `calvinklein` in a query |
|---|---|---|---|
| Exact capitals | 1 of 6 | missed | missed |
| Any capitals | 3 of 6 ("fashion", "changes", "wanted") | found | missed |
| **Any capitals, also written as one word** | 3 of 6, the same | found | found |

- **Decision**: the last one, with `not_brands` for words that a person has confirmed. It uses `default_brands()` from
  `assistant/safety/phrases.py`. In queries, single letters are skipped, because `h` is a brand and also a table alias.
- **Alternative**: leaving out common words with `is_common`, as `tests/test_trios.py` does today. Real brands would slip through.

## Which answers can be rated

- **Decision**: a new column on stored messages, set by code when the turn ends: true for a reply of kind answer, report or declined,
  and for a message that the safety check refused. False for questions back, deletion lists, failures, stopped questions and texts
  about limits or blocks.
- **Why**: the stored status alone cannot tell an answer from a question back.
- **Effect**: answers from before this change cannot be rated.

## The number that identifies an answer

- **Decision**: the existing `turn_id`, shown to the interfaces as `answer_id`. It is random, and the store also checks the owner.
- **Alternative**: the short code. It is made for reading aloud, and stored messages do not have it.

## Queries from the trace

- A trace step of kind `query` without an error is a query that worked.
- The trace cuts texts at 4,000 characters. A cut query cannot be used, so it is left out. If none is left, there is no suggestion.
- The record is read before the database transaction starts, so that reading a large file never blocks a chat.

## Writing to TOML files

- **Decision**: append text, check that the whole file can still be read, then replace it in one step.
- **Why**: Python can read TOML but not write it. Appending keeps all comments, and no library is needed.

## The offer and a later "yes"

- **Decision**: the offer is part of the stored message, so the safety check sees it and can rewrite "yes" to "always use tables". The
  agent's history gets a note with the same text. The reply itself, and so a saved report, does not contain it.
