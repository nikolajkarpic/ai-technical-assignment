# Tasks: User Memory, release 1 (style notes)

**Input**: Design documents from `specs/009-user-memory/`

**Tests**: included, offline and without keys. Release 2 (definitions and learning) gets its own list after spec 006.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)

## Phase 1: Foundation

- [X] T001 [P] Share the text check of `assistant/tone.py`, and create `assistant/memory.py` with the list of kinds, the checks of data-model.md and the marked block. Tests in `tests/test_memory.py` [tier:sonnet]
- [X] T002 [P] Add `MemoryItem` and `memory` in `TurnRecord` to `assistant/models.py`, and the table `memories` with save, replace, list, forget and forget everything to `assistant/storage/store.py`. Tests in `tests/test_memory.py`: limit with two writers at once, owner, an existing database [tier:sonnet]

## Phase 2: Stories 1 and 2 - remember, see, change, forget (P1)

- [X] T003 [US1] Add `remember`, `forget` and the memory section to `assistant/agent.py`, as in contracts/tools.md [tier:sonnet]
- [X] T004 [US1] Read and check the memory for a turn in `assistant/service.py`, and show the saved text below every kind of reply. Show it in every branch of `web/components/message.tsx` and in the deletion card. Tests in `tests/test_memory_flow.py` [tier:sonnet]
- [X] T005 [US1] Update the STYLE section of `prompts/analyst.md`: what is a note, what is not, order of styles, tone stays apart [tier:sonnet]
- [X] T006 [P] [US1] Record the items by kind and number in `assistant/tracing/`, `trace` and the export, never the text [tier:haiku]
- [X] T007 [US1] Browser test in `web/e2e/memory.spec.ts` with a scripted model in `tests/fake_api.py` [tier:sonnet]

## Phase 3: Story 3 - a note never hides or changes something important (P1)

- [X] T008 [P] [US3] Run the tests in `tests/test_tone_safety.py` also with harmful notes in the database: unsafe queries, other brands, private data and deletion are still stopped [tier:sonnet]
- [X] T009 [US3] Add `evals/cases/memory.toml`, the fields `memory` and `remembers` in `evals/__main__.py`, at most two cases in `pr`, and update `preferences.toml` and `evals/README.md`. Tests in `tests/test_evals.py` [tier:sonnet]

## Phase 4: Finish

- [X] T010 Update the documents listed in plan.md [tier:haiku]
- [X] T011 Run all offline and browser tests and the evaluation, one code review, and write `validation.md` [tier:sonnet]
