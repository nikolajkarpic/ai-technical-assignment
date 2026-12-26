# Research: User Memory

Findings from the code on 2026-12-26, at `main` after pull request 11. No open questions remain.

## The text check does not refuse ordinary notes

- **Decision**: reuse the check for tones.
- **Tested**: 18 style notes and 8 definitions, among them the text for the message that started this spec: none refused. For tones, 6
  of 40 were refused, because an ordinary word looked like a name. This can happen here too, so the message says how to reword.
- **Added**: a text with a placeholder of the masker, such as `[NAME_1]`, is refused, because the name behind it is lost.

## Where the items go in the instructions

- **Decision**: a function with `@analyst.instructions` between `_session` and `_tone`, read once when the turn starts.
- **Rationale**: `prompts/analyst.md` and `definitions.md` are cached for all users, and what the functions return comes after them.
  Claude rejects its earlier thinking if the instructions change between requests, so a change in a turn is told by the tool result.

## Showing the saved text

- **Decision**: use the field `offer` of `TurnResult`, which the CLI and the web chat already show below an answer.
- **Rationale**: little to change, and the text does not end up in a saved report.
- **To handle**: today it is filled only for complete answers and reports. A saved item must be shown after every kind of reply, also a
  failed one. The CLI shows the field after every reply. The web chat leaves it out
  for failed and declined replies (`web/components/message.tsx`), so it is added there. If something was saved, no offer is made in that
  answer.

## The safety check

- **Decision**: release 1 needs no change to `prompts/gate.md`: it already allows "setting, seeing or forgetting how answers should
  look". Release 2 adds saving the meaning of a word. Both are tested in the evaluation.
- **Risk**: the check rewrites the message before the agent sees it, so a style can lose words. The first evaluation case covers this.

## Figures in definitions (release 2)

- A definition can hold a number, such as "big orders = orders over $200". Work on checking figures against query results is in progress
  on the branch `check-figures-against-results`. Merge it before release 2, and test that repeating such a number is accepted.

## Two windows at once

- **Decision**: count and save in one write transaction, so that a sixth note cannot slip in.
