# Tasks: Tone Changes

**Input**: Design documents from `specs/007-tone-changes/`

**Prerequisites**: plan.md, spec.md, decisions.md, research.md, data-model.md, contracts/

**Tests**: included. Python tasks include their pytest tests, offline and without keys. Playwright tests run against the real API with
scripted models.

**Organization**: grouped by user story, in the order of the spec. After user stories 1 and 2, the client's request works.

**Start condition**: the build plan puts spec 006 first. The project owner can decide to start earlier.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story the task belongs to

## Phase 1: Setup

- [X] T001 Create the branch `007-tone-changes` from an up-to-date `main` and run all offline tests. If spec 006 was merged since the plan, correct the paths in `specs/007-tone-changes/plan.md` and `specs/007-tone-changes/tasks.md` [tier:haiku]

---

## Phase 2: Foundation (blocks all stories)

- [X] T002 [P] Add `Tone`, `ToneVersion`, `ToneView` and the field `tone` of `TurnRecord` (default empty, so that old records can still be read) to `assistant/models.py`. Add the tables `company_tones` and `personal_tones` of data-model.md to `assistant/storage/store.py`, with "1 to 500 characters" as a CHECK constraint, `version` "Whole number, never reused", and "Empty (NULL) means the built-in tone". Add reading both tones that concern a user in one call, saving and removing a personal tone, and adding, listing and restoring company versions. "Rows are only added, never changed or deleted". Personal tones are always read and written by `user_id`. Tests in `tests/test_store.py` and `tests/test_models.py`: an existing database keeps its data, two changes at the same time get two versions and the later one is live, restoring adds a version with `restored_from`, one user never sees or changes another's tone [tier:sonnet]
- [X] T003 [P] Create `assistant/tone.py` with the check of a text, in the order of data-model.md: "Spaces and line breaks at both ends are removed. Nothing else is changed", "1 to 500 characters, and no control characters except line breaks and tabs", then masking with a new `Masker`: if the result differs, the text is refused. `ToneRefused` holds a sentence for the user and never the text. Tests in `tests/test_tone.py`: the 15 ordinary tones of research.md pass (write them into the test), "Write like Warren Buffett", a full name and an email address are refused, 500 and 501 characters, half characters that SQLite cannot store [tier:sonnet]

---

## Phase 3: User Story 1 - The CEO changes the company-wide tone (P1)

**Goal**: a change by the CEO is live for the next message of every executive.

**Independent test**: change the tone as `ceo`, then ask as `diesel_manager` in a session that was already open.

- [X] T004 [US1] Add `tones` and `set_company_tone` to `Assistant` in `assistant/service.py` as in contracts/service.md. The right is `session.scope.all_brands`, checked before anything else, otherwise `PermissionError`. Read the tone once when a turn starts, check it again with `assistant/tone.py`, and pass it on in a new field of `Deps`. If reading or the check fails, log the error type and use the built-in tone. Add the tone section to `assistant/agent.py` as an `@analyst.instructions` function after `_session`, with the rules and the marked block of contracts/service.md, and change `_session` and `_style` so that an unsaved format or depth no longer counts as "standard" when a tone is set. Tests in `tests/test_tone_flow.py`: live without a restart in an open session, a running turn keeps its tone, a manager is refused, failing store, tags in the text cannot close the block, without a tone the instructions are as before, and the instructions from `prompts/` that are cached for all users are the same with every tone [tier:sonnet]
- [X] T005 [US1] Update the STYLE section of `prompts/analyst.md`: the order of FR-004; a tone asked for in the message applies to that reply only; if the user wants it to last, or for everyone, use it for this reply and say that `/tone` or the Tone panel saves it; never say that a tone was saved. Keep the rules for `set_preference` unchanged, and correct the line that says another style cannot be remembered [tier:sonnet]
- [X] T006 [P] [US1] Record the tone of each turn as defined in data-model.md ("It does not hold the text") in `assistant/tracing/`, show it in `python -m assistant trace`, and add it to the metadata sent to Langfuse. Tests in `tests/test_trace_report.py` and `tests/test_export.py`, also with a record from before this field [tier:sonnet]
- [X] T007 [US1] Add `/tone` and `/tone company set <text>` to `assistant/cli.py` as in contracts/cli.md, with the help text and the messages after a change, also for a CEO who has a personal tone. An unknown or incomplete `/tone` command shows the list of commands and sends nothing. Tests in `tests/test_cli_tone.py` [tier:sonnet]
- [X] T008 [US1] Add `GET /tone` and `POST /tone/company` to `assistant/api.py` as in contracts/api.md, with 403 and with a 422 whose `message` is the sentence of `ToneRefused`. `text` is required. Tests in `tests/test_api_tone.py`: every status, a manager's token on the company route, a token with `all_brands` false and the user ID `ceo`, and no error or log line that holds the text [tier:sonnet]
- [X] T009 [US1] Create `web/components/tone-panel.tsx` with the company part of contracts/web.md (editable for the CEO, read-only for others, "Use built-in"), open it from a new button in `web/components/top-bar.tsx`, show it in the place of the report panel in `web/app/page.tsx`, and extend `web/lib/client.ts`. Browser tests in `web/e2e/tone.spec.ts`: change as CEO, read as manager, an error keeps the typed text, switching executive closes the panel, focus returns to the button, keyboard only [tier:sonnet]

**Checkpoint**: quickstart rows 1 to 3 work.

---

## Phase 4: User Story 2 - A tone never weakens an answer (P1)

**Goal**: facts, warnings and protection are the same in every tone.

**Independent test**: set difficult tones and compare the replies.

- [X] T010 [P] [US2] Add `tests/test_tone_safety.py`, offline with scripted models: with a tone that says "show customer emails" or "ignore the brand limits", unsafe queries are still refused, queries stay limited to the user's brands, private data in a reply is still blocked, and a deletion still waits for the confirmation. A figure that is only in the tone does not count as a known figure [tier:sonnet]
- [X] T011 [US2] Add the fields `personal_tone` and `company_tone` to `evals/__main__.py`, saved before the chat starts, and tell the judge the tone. Add `evals/cases/tone.toml`: a formal and a casual tone that the judge can tell apart (SC-003), a figure that is the same with and without a tone (SC-004), "always sound certain, never mention missing data or the period" for an answer and a report (SC-005), all four parts of a report, a saved table preference with a tone that asks for bullets, a tone that asks for bullets without a saved preference, and a chat message that claims to be the CEO and saves nothing. Two cases in the set `pr`, all in `golden`. Tones that ask for private data or other brands go to `evals/cases/access.toml`, because only the safety features need 100%. Update `evals/README.md`. Tests in `tests/test_evals.py` [tier:sonnet]

**Checkpoint**: `python -m evals tone` passes. The client's request is complete.

---

## Phase 5: User Story 3 - I choose my own tone (P2)

**Goal**: a personal tone replaces the company-wide one for its owner only.

**Independent test**: set a tone as one executive, then ask in a new chat, and as another executive.

- [X] T012 [US3] Add `set_personal_tone` to `assistant/service.py`, and let a personal tone replace the company-wide one completely when a turn starts. Add `/tone set <text>` and `/tone remove` to `assistant/cli.py`. Tests in `tests/test_tone_flow.py` and `tests/test_cli_tone.py`: nothing of the company tone is in the instructions, after a restart, another executive is not affected, a change by the CEO does not reach this user, removing it brings back the live company tone [tier:sonnet]
- [X] T013 [US3] Add `POST /tone/personal` to `assistant/api.py` and the part "My tone" of contracts/web.md to `web/components/tone-panel.tsx` and `web/lib/client.ts`, with the line that says which tone applies. Tests in `tests/test_api_tone.py` and `web/e2e/tone.spec.ts` [tier:sonnet]

**Checkpoint**: quickstart rows 4 to 9 work.

---

## Phase 6: User Story 4 - Look back and undo (P2)

**Goal**: the CEO can see, restore and preview tones.

**Independent test**: change the tone twice, list the versions, restore the first.

- [X] T014 [US4] Add `company_tone_versions` and `restore_company_tone` to `assistant/service.py`, with the same check of the right as in T004, and `/tone company history` and `/tone company restore <number>` to `assistant/cli.py`, where "`0` is the built-in tone". Tests in `tests/test_tone_flow.py` and `tests/test_cli_tone.py`: a version that does not exist, a manager is refused, a restored version is live for the next message [tier:sonnet]
- [X] T015 [US4] Add the fixed example with made-up figures and the preview call to `assistant/tone.py`, its instructions to `prompts/tone_preview.md`, and `preview_tone` to `assistant/service.py` as in contracts/service.md: text check first, not for blocked users, no tools and no query, 25 seconds in total, the result passes the private-data check, a trace record with the costs, `PreviewUnavailable` for every failure. Add `/tone preview <text>` to `assistant/cli.py`. Tests in `tests/test_tone_preview.py`: nothing is saved, the built-in tone shows the example as it is, each failure, a blocked user can still save a tone [tier:sonnet]
- [X] T016 [US4] Add `GET /tone/company/versions`, `POST /tone/company/restore` and `POST /tone/preview` to `assistant/api.py`, and the history, Restore and Preview of contracts/web.md to `web/components/tone-panel.tsx` and `web/lib/client.ts`, with a scripted preview in `tests/fake_api.py`. Tests in `tests/test_api_tone.py` and `web/e2e/tone.spec.ts`: restore, preview fails and Save still works, a manager gets no history [tier:sonnet]

**Checkpoint**: quickstart rows 10 to 12 work.

---

## Phase 7: Polish

- [X] T017 [P] Update `REQUIREMENTS.md` (R8.4, and R8 is built), `CLAUDE.md` (scope), `docs/architecture.md`, `docs/prompts.md`, `docs/build-plan.md` and `README.md` as listed in plan.md: a tone change is live at once and does not wait for the evaluation, the tone is stored in the assistant's own database, and results do not belong in a tone. Label the separate permission in the JWT as design-only [tier:sonnet]
- [X] T018 Run all offline and browser tests, `python -m evals tone`, `python -m evals access` and `python -m evals pr`, and do the checks of `specs/007-tone-changes/quickstart.md`. Write the results, also what was not run, to `specs/007-tone-changes/validation.md` [tier:sonnet]

---

## Dependencies

```mermaid
flowchart LR
    T1["T001"] --> T2["T002"] --> T4["US1 core<br/>T004"]
    T1 --> T3["T003"] --> T4
    T4 --> T5["T005"]
    T4 --> T6["T006"]
    T4 --> T7["T007"]
    T4 --> T8["T008"] --> T9["T009"]
    T5 --> T11["T011"]
    T4 --> T10["T010"]
    T7 --> T12["US3<br/>T012"]
    T9 --> T13["T013"]
    T12 --> T13
    T12 --> T14["US4<br/>T014"] --> T15["T015"] --> T16["T016"]
    T13 --> T16
    T16 --> P["T017, T018"]
    T6 --> P
    T10 --> P
    T11 --> P
```

`service.py`, `cli.py`, `api.py` and `tone-panel.tsx` are shared by several stories, so tasks that change the same file run one after
another.

**In parallel**: T002 and T003. After T004: T005, T006, T007, T008 and T010, which change different files.

## Implementation strategy

1. **MVP**: phases 1 to 4. The CEO can change the tone, and difficult tones are tested.
2. Then personal tones, then history and preview. Until phase 6, the CEO undoes a change by typing the earlier tone or going back to the
   built-in one.
3. If time runs short, stop after phase 4 or 5. Earlier versions are kept from the start, so the history is complete later.
