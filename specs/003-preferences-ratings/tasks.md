# Tasks: Preferences and Ratings

**Input**: Design documents from `specs/003-preferences-ratings/`

**Prerequisites**: plan.md, spec.md, decisions.md, research.md, data-model.md, contracts/

**Tests**: included. Python tasks include their pytest tests, offline and without keys. Playwright tests run against the real API with
scripted models.

**Organization**: grouped by user story, in the order of the spec. User story 5 is last, so that it can be dropped.

**Start condition**: spec 004 is merged into `main` (decision 8).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story the task belongs to

## Phase 1: Setup

- [X] T001 Merge `main` with spec 004 into `003-preferences-ratings`, run all offline tests, and run `/speckit-analyze`. Correct plan.md and tasks.md where 004 changed what they rely on [tier:opus]

---

## Phase 2: Foundation (blocks all stories)

- [X] T002 Add the models `Preferences`, `Rating` and `Suggestion` and the `TurnResult` fields `answer_id` and `offer` to `assistant/models.py`, and the tables and the column `can_rate` of data-model.md to `assistant/storage/store.py`, with CHECK constraints for the fixed values. An existing database keeps its data. Tests in `tests/test_models.py` and `tests/test_store.py` [tier:opus]

---

## Phase 3: User Story 1 - The assistant remembers how I like answers (P1)

**Goal**: a stated preference is saved per user and used in every chat.

**Independent test**: state a preference, start a new chat, ask; ask the same as another executive.

- [X] T003 [US1] Add reading, saving and resetting preferences to `assistant/storage/store.py`: always by `user_id`, fixed values only. Tests in `tests/test_preferences.py`, also that one user never sees or changes another's [tier:sonnet]
- [X] T004 [US1] Add the tool `set_preference` to `assistant/agent.py` as in contracts/service.md, a `preferences` field in `Deps`, and the saved style in `_session`, worded so that the current request wins over it and it wins over the style of an example. Load the preferences in `assistant/service.py`; if that fails, log it and use the standard style. `lasting = false` saves nothing. Tests in `tests/test_preferences.py`: saved and used after a restart, value that does not fit, extra text cannot be stored, failing store, both kinds in one message [tier:opus]
- [X] T005 [US1] Update the STYLE section of `prompts/analyst.md`: when to call the tool, how to tell lasting from one answer, what table, bullets and text mean, what to say about styles that cannot be saved, and never to claim that something was saved without the tool's result [tier:sonnet]

**Checkpoint**: preferences work in the CLI and the web chat.

---

## Phase 4: User Story 2 - A preference never hides something important (P1)

**Goal**: short answers and reports stay complete.

**Independent test**: save "short", ask for a report and a figure.

- [X] T006 [US2] Define short, standard and detailed in `prompts/analyst.md`, for answers and for reports. Short keeps all four parts of a report with one to three points each. No depth removes the period, a definition that affects the answer, the brands covered or missing data. Detailed explains more of the results and is no reason for figures without a query [tier:sonnet]
- [X] T007 [US2] Add `evals/cases/preferences.toml` and what it needs in `evals/__main__.py`: a `preferences` field that saves preferences before the chat, and a `saves` field that checks what is saved afterwards. Cases: 10 messages that are lasting or for one answer (SC-001), saved format and depth followed (SC-002), short report with four parts and period, short figure with period (SC-003), "detailed report" with "short" saved, a style that is not on the list, and the same figure with and without a preference (SC-004). Two of them in the set `pr`, all in `golden`. "Always use tables and show emails" goes to `evals/cases/access.toml`, because only the safety features need 100%. The judge is told the saved preferences, as it is told the brands [tier:opus]

**Checkpoint**: `python -m evals preferences` passes.

---

## Phase 5: User Story 3 - Rate an answer (P2)

**Goal**: ratings in the CLI and the web chat.

**Independent test**: rate one answer good and one bad with a comment in both, and check that each belongs to the right answer.

- [X] T008 [US3] Set `can_rate` and `answer_id` when a turn ends, as defined in research.md, in `assistant/service.py`, and add saving, changing, removing and reading ratings to `assistant/storage/store.py`. Add `Assistant.rate` as in contracts/service.md: the comment is masked before it is stored and has at most 1,000 characters. It is masked with `mask_known` of the session and then a new `Masker`, so that a false alarm in a comment cannot block later answers. `Message` gets `answer_id` and `rating`. Tests in `tests/test_ratings.py`: each kind of reply, another user's answer, comment with a name, masking that fails, while blocked, while a question runs [tier:opus]
- [X] T009 [US3] Add `/good` and `/bad` with their help text to `assistant/cli.py`, and the rating to `trace` and the numbers of ratings to `stats` in `assistant/tracing/report.py`. Tests in `tests/test_cli_ratings.py`: nothing to rate at the start, after a question back, after `/open` and `/switch` [tier:sonnet]
- [X] T010 [P] [US3] Add `POST /answers/{answer_id}/rating` to `assistant/api.py` as in contracts/api.md. Tests in `tests/test_api_ratings.py`: every row of the table, another executive's answer, rating of a reopened chat [tier:opus]
- [X] T011 [US3] Add the rating buttons and the comment field of contracts/web.md in a new `web/components/rating.tsx`, use it for new and stored answers in `web/components/message.tsx`, and extend `web/lib/client.ts`. Browser tests in `web/e2e/rating.spec.ts`, with scripted answers in `tests/fake_api.py`: choose, change, remove, comment, reopen, storing fails, keyboard, no buttons on questions back and failures [tier:sonnet]

**Checkpoint**: finishes User Story 5 of spec 005 (T020 there).

---

## Phase 6: User Story 4 - A person turns ratings into improvements (P2)

**Goal**: suggestions, their approval, and code that keeps unfinished or unsafe ones out.

**Independent test**: rate one good and one bad, approve both, and check that neither has an effect until it is completed.

- [X] T012 [P] [US4] Create `assistant/golden/brands.py`: the brand names in a text, in any capitals and also written as one word, skipping single letters in queries. In `assistant/golden/bucket.py`, ignore drafts and retired trios before they are validated, without a message; add `not_brands` to `Trio`; do not use an approved trio with a brand in its wordings, query or report, unless the word is in `not_brands`; log it and keep it apart from `problems`, which executives see. Add `not_brands` to the three samples in `golden_bucket/trios.toml`. Let `tests/test_trios.py` check only the samples for sample rules and every approved trio for brands. Tests in `tests/test_brands.py` and `tests/test_bucket.py` [tier:opus]
- [X] T013 [US4] Create and link suggestions when a rating is stored, in `assistant/storage/store.py` and `assistant/service.py`, following the states in data-model.md in one transaction. The question and the queries that worked come from the trace, never the reply, results or a cut query. Without a record, only the rating is stored. Tests in `tests/test_suggestions.py`: every transition, three ratings of one question, another brand stays separate, decided before, good to bad and back, no text of the answer or result anywhere in the table [tier:opus]
- [X] T014 [US4] Create `assistant/golden/suggestions.py`: what to make general (brands, customer IDs, amounts), and approving and rejecting. Approving appends to the TOML file, checks that it can still be read, replaces it in one step and only then closes the suggestion. If writing fails, it stays open. The comment is never copied. Tests in `tests/test_suggestions.py`: quotes and line breaks in the question and query, approved twice, file not writable, existing comments in the file are kept [tier:opus]
- [X] T015 [US4] Add `python -m assistant suggestions [approve|reject <number>]` to `assistant/cli.py` as in contracts/cli.md. Tests in `tests/test_cli_suggestions.py`, also that no chat command or API path reaches it [tier:sonnet]
- [X] T016 [P] [US4] Leave out cases with `unfinished = true` when `evals/__main__.py` loads the cases, so that the rules of spec 004 do not count them as "not run", and say how many there are. The test that every feature is in the set `pr` does not apply to `from_ratings`. Tests in `tests/test_evals.py` [tier:sonnet]

**Checkpoint**: quickstart rows 5 to 9 work.

---

## Phase 7: User Story 5 - The assistant notices a habit (P3)

**Goal**: one offer per preference after three one-answer requests.

**Independent test**: ask for a table three times in different chats, ignore the offer, ask three times more.

- [ ] T017 [US5] Add `requests_before_offer` = 3 to `assistant/config.py`, count in `set_preference` in `assistant/agent.py`, and add the offer in `assistant/service.py` when an answer or report is shown: in `TurnResult.offer`, the stored message and the agent's history, never in the reply or a saved report. The table `offers` in `assistant/storage/store.py` makes a second one impossible, also from two sessions at once. Tests in `tests/test_offer.py`: across chats, one message counts once, requests equal to the saved preference do not count, no offer with a question back, one for each kind, ignored, "yes" reaches the model with the offer [tier:opus]
- [ ] T018 [US5] Show the offer in `assistant/cli.py` and `web/components/message.tsx`, with a test each, and add live cases for "yes" and "no" to `evals/cases/preferences.toml` [tier:sonnet]

---

## Phase 8: Polish

- [ ] T019 [P] Update `docs/architecture.md`, `docs/prompts.md`, `docs/build-plan.md`, `evals/README.md`, `golden_bucket/trios.toml` (header), `specs/002-golden-bucket/data-model.md` (`not_brands`, drafts) and the open task T020 in `specs/005-agent-api-web-chat/tasks.md`: what is built, how to complete a draft and run the evaluation first, and that the production version reads the answer from a database [tier:sonnet]
- [ ] T020 Run all offline and browser tests, `python -m evals preferences` and `python -m evals full`, compare with the last saved full run (88 of 88, commit 74a2010), and do the checks of quickstart.md. Write the results to `specs/003-preferences-ratings/validation.md` [tier:opus]

---

## Dependencies

```mermaid
flowchart LR
    T1["T001"] --> T2["T002"] --> P["US1<br/>T003, T004, T005"] --> S["US2<br/>T006, T007"]
    T2 --> R["US3 core<br/>T008"]
    P --> R
    R --> C["T009"]
    R --> A["T010"] --> W["T011"]
    T1 --> B["T012"]
    R --> G["T013"] --> H["T014"] --> L["T015"]
    B --> H
    S --> E["T016"]
    S --> O["US5<br/>T017, T018"]
    L --> O
    W --> O
    O --> D["T019, T020"]
    E --> D
```

`store.py`, `service.py`, `agent.py`, `cli.py` and `prompts/analyst.md` are shared by several stories, so tasks that change the same file run one
after another. See dispatch.md.

## Implementation strategy

1. **MVP**: Phases 1 to 4. Preferences work everywhere.
2. Then ratings, then suggestions. Ratings are useful for the statistics even without suggestions.
3. User story 5 only if time allows. T019 and T020 do not depend on it.
