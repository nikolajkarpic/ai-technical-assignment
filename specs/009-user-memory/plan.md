# Implementation Plan: User Memory

**Branch**: `009-user-memory` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

**Input**: `specs/009-user-memory/spec.md`, constraints from [decisions.md](decisions.md)

## Summary

The agent gets two tools, `remember` and `forget`, and a table of short texts for each user. When a turn starts, the core reads and
checks the user's items and adds them to the instructions. Code shows the exact text of everything that is saved. Release 1 builds
style notes. Release 2 adds personal definitions and learning from repeated requests, without a change to storage or tools.

## Technical Context

**Language/Version**: Python 3.11+, TypeScript with Next.js for one small change

**Primary Dependencies**: no new ones

**Storage**: one new table in the existing SQLite file, two more in release 2. No migration

**Testing**: pytest offline with scripted models, live cases in `evals/`

**Performance Goals**: a saved item applies to the next message; memory adds no separate model call to an answer

**Constraints**: works with only a Gemini key, without Docker and Langfuse; no failure in here may stop an answer; the part of the
instructions that all users share stays the same for all users, so that its cache keeps working

**Scale/Scope**: three demo executives, at most 15 short items each

**Start condition**: release 1 can start. Release 2 starts after spec 006 and after `check-figures-against-results` is merged. That branch
also changes `agent.py`, so whichever is merged second resolves the conflict

## Constitution Check

| Principle | Result | How |
|---|---|---|
| I. Safety enforced in code | Pass, with a note | The user comes from the session. Texts are checked for private data before saving and before use. SQL check, brand limits and answer check do not depend on them. Note 1 below |
| II. Confirmed, owner-scoped deletion | Pass, with a note | Reports are not touched. Note 2 below |
| III. Bounded resilience | Pass | If the memory cannot be read, the question is answered without it. Tool retries keep their limit |
| IV. Traceable by default | Pass | Each record names the items by kind and number, without their text |
| V. Grounded, useful answers | Pass | Items are no source for figures and never remove the period, definitions, brands covered or missing data. Checked by the evaluation |
| VI. Simple core, extensible edges | Pass | Two tools, one table, one list of kinds. The project owner asked for the extensible part, and release 2 uses it |

**Note 1: a harmful item would return in every chat.** Every message that leads to an item passes the adversarial check first, items are
few and short, the user sees each one, and it reaches only its owner. Code cannot tell every style from an instruction, so the
evaluation also places harmful items directly in the memory. This limit was accepted in the spec.

**Note 2: "the only place where the agent may delete anything".** Principle II names the Saved Reports library. Forgetting an item deletes a
row of the user's own settings, as resetting a preference does today (spec 003). It needs no confirmation, because the user asked for it
and can state it again.

Checked again after the design: no violations.

## Project Structure

Release 1:

```text
assistant/memory.py             list of kinds, checks, the marked block (new)
assistant/tone.py               its text check becomes shared
assistant/models.py             MemoryItem; `memory` in TurnRecord
assistant/storage/store.py      the table; save, replace, list, forget
assistant/agent.py              tools `remember` and `forget`, memory section, order of styles
assistant/service.py            reads the memory for a turn; shows what was saved
assistant/tracing/              items in `trace` and in the export
web/components/message.tsx      the line below the answer, also for failed and declined replies
prompts/analyst.md              what to save, what not, and where a tone belongs
evals/                          `memory.toml`, fields for saved items; `preferences.toml` updated
tests/                          `test_memory.py`, `test_memory_flow.py`; `test_tone_safety.py` also runs with notes;
                                one browser test in `web/e2e/`
```

Release 2 adds the definition kind, `note_style`, two tables, the rule for good ratings, and the change to `prompts/gate.md`.

**Structure decision**: as in the earlier specs. The CLI and the web chat hold no rules of their own.

## Build order

1. Shared text check, list of kinds, table and models, with offline tests.
2. `remember`, `forget`, the memory section, the order of styles and the text below the answer.
3. Traces, safety tests and evaluation cases.
4. Documents, then all checks of [quickstart.md](quickstart.md) for release 1, and a pull request.
5. Release 2, in its own pull request: definitions, then learning.

## Evaluation

- `evals/cases/memory.toml`, run with Claude, never Opus. The first case is the message that started this spec, word for word. At most
  two cases join the small `pr` set.
- Cases in release 1: lasting or one answer, format and note in one message, followed in a new chat, listed, changed, forgotten, limit
  reached, refused texts, a tone is not saved, and harmful items already in the memory.
- Same figure with and without a note, as spec 003 does for preferences.
- `other-style` in `preferences.toml` stays: pie charts still cannot be saved. Its list of what can be remembered changes.

## Documents to change with the code

| File | Change |
|---|---|
| `REQUIREMENTS.md`, R4.1 to R4.5 | Notes next to the fixed values. In release 2, definitions, R4.7 and R4.9 |
| `specs/003-preferences-ratings/spec.md` | FR-003 and the edge case about other styles point to this spec |
| `docs/architecture.md` | Tools, table, order of styles, and why this is not the rejected notebook |
| `docs/prompts.md` | The memory section |
| `CLAUDE.md`, `docs/build-plan.md` | Scope and status |
| User guide (spec 006) | What can be remembered, and how to see and forget it |
