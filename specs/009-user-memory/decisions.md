# Decisions: User Memory

Approved by the project owner on 2026-12-26 with the draft plan, which replaced the separate architecture interview. The plan must
follow them.

## 1. One table and one list of kinds

- **Decision**: a table `memories` (user, kind, text, date) in the existing SQLite file. One list in `assistant/memory.py` gives each
  kind its limits, its check and its rule for the model. Format and depth stay in `preferences`.
- **Why**: a new kind is one entry in that list. Storage, tools, viewing and forgetting stay the same. Nothing is migrated.
- **Rejected**: one table for each kind; moving format and depth, which works today and has fixed values; the `Memory` feature of
  `pydantic-ai-harness`, a free notebook that the model writes in.

## 2. Two new tools, and code decides

- **Decision**: `remember` and `forget`. The model proposes a text. Code supplies the user, checks the text and enforces the limits.
  `set_preference` stays for format and depth.
- **Why**: new capabilities are new tools (constitution VI).

## 3. Code shows what was saved

- **Decision**: code adds the exact saved text below the answer, in the place where it shows an offer today.
- **Why**: the user must always see it, also if the model forgets or rewords it. It also exposes a note nobody asked for.
- **Rejected**: leaving it to the model.

## 4. Same text check as for tones

- **Decision**: the check in `assistant/tone.py` becomes shared, with a limit for each use. It runs before saving and before each use.
- **Limit**: it finds private data, not harmful instructions. Access, queries, privacy and deletion are enforced elsewhere in code.
  The rest is covered by clear instructions and the evaluation, as decided for tones.

## 5. The model matches, code counts

- **Decision**: the model sees the user's recent one-answer style requests with numbers and says which one a new request repeats.
  Code counts, offers and, after a "yes", saves the stored text.
- **Rejected**: comparing meanings with embeddings, because it adds a model call and a threshold to tune.

## 6. No shared example from an answer with personal definitions

- **Decision**: a good rating creates no suggested example if the user had a personal definition in that turn. The rating is kept.
- **Why**: one person's meaning must not reach everyone through the Golden Bucket. Code can enforce this.
- **Cost**: some good examples are lost, also when the definition played no part in the answer.
- **Rejected**: a warning to the reviewer, because it relies on a person noticing it.

## 7. Two releases

- **Decision**: release 1 is style notes: save, show, change, forget and apply. Then spec 006 (Docker and user guide). Release 2 is
  personal definitions and learning.
- **Why**: the message that started this spec works after release 1, and the client needs spec 006 to run the project.
