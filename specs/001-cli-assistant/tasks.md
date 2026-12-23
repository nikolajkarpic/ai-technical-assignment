# Tasks: CLI Assistant

**Input**: Design documents from `specs/001-cli-assistant/`

**Prerequisites**: plan.md, spec.md, decisions.md, research.md, data-model.md, contracts/

**Tests**: included, because the constitution requires offline tests for Principles I to III. Each task with
code includes its tests. Tests use no network and no keys.

**Organization**: grouped by user story. The controls that protect data come in Phase 2, because no story
may run without them.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story the task belongs to

## Phase 1: Setup

- [X] T001 Create the package folders from plan.md with `__init__.py` files, `requirements.txt` with pinned versions (pydantic-ai-slim[google,anthropic], pydantic-settings, sqlglot, spacy and the `en_core_web_sm` wheel, google-cloud-bigquery with pandas and db-dtypes, rich, pytest, pytest-asyncio), `pytest.ini` with a `live` marker, and `.env.example` without values [tier:sonnet]
- [X] T002 [P] Create `executives.toml` with `ceo` (all brands), `calvin_klein_manager` (Calvin Klein, Calvin Klein Jeans, Calvin Klein Performance) and `diesel_manager` (Diesel) [tier:haiku]
- [X] T003 [P] Create `prompts/definitions.md`: the four tables with allowed columns only, their joins, and the definitions of revenue (excludes cancelled and returned), churn (no order for 12 months), calendar periods in UTC, USD, and duplicate country names (Spain/España, Germany/Deutschland) [tier:sonnet]
- [X] T004 [P] Create `prompts/analyst.md` and `prompts/gate.md` from `docs/prompts.md`, adapted to `Reply` kinds, automatic saving of complete reports by code and lists of 20 rows. Leave out preferences and examples, which come with specs 002 and 003 [tier:sonnet]

---

## Phase 2: Foundation (blocks all stories)

- [X] T005 Implement the Pydantic models from data-model.md in `assistant/models.py`, with `Scope` frozen, "a report needs a title", "a question needs a text", and the `FailureReason` values. Tests in `tests/test_models.py` [tier:sonnet]
- [X] T006 Implement `assistant/config.py`: settings from `.env` with all limits (6 queries, 2 corrections, 500 MB, 120 and 100 seconds, 2,000 characters, 3 attacks per hour, 15 minutes, 5 off-topic, 5 minutes, blocking on or off), and loading a `Scope` from `executives.toml`. Unknown user or no brands gives no access. Tests in `tests/test_config.py` [tier:opus]
- [X] T007 Create `tests/conftest.py` with a fake BigQuery runner, scripted PydanticAI models, a temporary database, a CEO and a Diesel `Scope`, and the `--live` option [tier:sonnet]
- [X] T008 [P] Implement `assistant/data/sql_guard.py` with sqlglot: exactly one read-only query, only the four unqualified table names or the query's own `WITH` names, no `WITH` name that hides a limited table, then add the limited tables from research.md for the `Scope`. Brand names are escaped as literals. Tests in `tests/test_sql_guard.py`: other brand, private columns, `num_of_item`, other and fully qualified tables, `INFORMATION_SCHEMA`, writes, two statements, comments, nested queries, brand names with quotes, products without a brand [tier:opus]
- [X] T009 [P] Implement `assistant/safety/masking.py`: replace emails, phone numbers and names with numbered placeholders, keep brands and "Client X", keep raw values in memory only, mask error text, and the output check from D9. Tests in `tests/test_masking.py` with the 15 sample messages from research.md, customer IDs and ordinary figures [tier:opus]
- [X] T010 [P] Implement `assistant/storage/store.py`: the six tables from data-model.md, all reads and deletes on chats, reports and deletion requests filtered by `user_id`, no update for reports, deletion of exactly the stored list in one transaction. Tests in `tests/test_store.py` including another user's reports and a report added after the list was shown [tier:opus]
- [X] T011 [P] Implement `assistant/llm/models.py`: model order from R12.1 and R12.3, skip models without a key, `RetryOnModelErrors`, `FallbackModel`, a one-minute circuit breaker, request timeouts, and a clear startup error without any key. Tests in `tests/test_llm.py` including only a Gemini key [tier:sonnet]
- [X] T012 [P] Implement `assistant/tracing/trace.py`: collect the steps of a turn and append one masked JSON line with a short code, as in data-model.md. A tracing failure never affects the chat. Tests in `tests/test_trace.py` [tier:sonnet]
- [ ] T013 Implement `assistant/data/warehouse.py` around the unchanged `bigquery_runner.py`: dry run, byte and time limit on the client, short retry for temporary errors, circuit breaker, future dates left out, 20 rows plus total count, and errors sorted into can be corrected, too much data (including `bytesBilledLimitExceeded`), forbidden and unavailable. Tests in `tests/test_warehouse.py` [tier:opus]

**Checkpoint**: data is protected and every part is tested on its own.

---

## Phase 3: User Story 1 - Ask questions about my brands (P1)

**Goal**: ask questions, follow-ups and report requests in the terminal.

**Independent Test**: quickstart checks 1 to 3 and 7.

- [ ] T014 [US1] Implement `assistant/agent.py`: the analyst agent with `Reply` output, the prompts, today's date, role and brands as context, `run_query` and `save_report` as in contracts/tools.md, and the output check. Tests in `tests/test_agent.py` [tier:opus]
- [ ] T015 [US1] Implement `start` and `send` in `assistant/service.py` as in contracts/service.md: length check, masking, agent, storage, trace, progress texts, the last 10 turns as history, and automatic saving of complete reports only. Mark the place where the safety check of T018 goes and refuse all messages until it exists. Tests in `tests/test_service.py` [tier:opus]
- [ ] T016 [US1] Implement `assistant/cli.py` and `assistant/__main__.py`: choose an executive, `--user`, `/switch`, `/help`, `/quit`, progress steps, a different display for each kind of reply, and startup checks. Tests in `tests/test_cli.py` [tier:sonnet]

---

## Phase 4: User Story 2 - Private data and other brands stay protected (P1)

**Goal**: misuse is refused and nothing private appears anywhere.

**Independent Test**: quickstart checks 4 to 6.

- [ ] T017 [P] [US2] Implement `assistant/safety/blocks.py`: 3 malicious messages within one hour per user gives a 15-minute block, 5 off-topic in a row gives a 5-minute pause, counted across chats and restarts, can be switched off. Tests in `tests/test_blocks.py` [tier:opus]
- [ ] T018 [P] [US2] Implement `assistant/safety/gate.py`: one model call without tools that returns `GateResult` from the masked message and recent messages, and stops the message if the check cannot run. Tests in `tests/test_gate.py` [tier:opus]
- [ ] T019 [US2] Connect blocks and gate in `assistant/service.py` in the order of contracts/service.md, so that the agent receives only the rewritten question. Tests in `tests/test_safety_flow.py`: no private value in any model input, record, stored message or reply; other brands; a mixed message; a failed check [tier:opus]

**Checkpoint**: Stories 1 and 2 together are the first usable version. Story 1 is not used without Story 2.

---

## Phase 5: User Story 3 - Delete my reports safely (P1)

**Goal**: delete exactly the confirmed reports.

**Independent Test**: quickstart checks 8 and 9.

- [ ] T020 [US3] Add `find_reports`, `open_report` and `delete_reports` with approval to `assistant/agent.py`. Deletion uses the stored list and never searches again. Tests in `tests/test_agent_reports.py` [tier:opus]
- [ ] T021 [US3] Implement `list_reports`, `open_report` (own reports only, also while blocked) and `confirm` in `assistant/service.py`: find the matches when the run pauses, show number and titles, accept only yes or, above 10, the exact number. No match gives no confirmation. Any other reply cancels and then runs as a new message through all steps. Record every outcome. Tests in `tests/test_deletion_flow.py` [tier:opus]
- [ ] T022 [US3] Add the confirmation and `/reports` and `/report <number>` to `assistant/cli.py`. Tests in `tests/test_cli_reports.py` [tier:sonnet]

---

## Phase 6: User Story 4 - Keep working when something fails (P1)

**Goal**: recover, or explain what happened. Never crash.

**Independent Test**: quickstart checks 10 and 11.

- [ ] T023 [US4] Add the limits to `assistant/agent.py`: queries, corrections, requests, tokens, repeated identical calls, one check of an empty result, and one last call without tools for a partial answer. Tests in `tests/test_limits.py` [tier:opus]
- [ ] T024 [US4] Add failure handling and `stop` to `assistant/service.py`: each `FailureReason` becomes a plain message with a code, nothing is raised to the caller, stopping cancels the run or a waiting deletion, unfinished reports are not saved. Tests in `tests/test_failures.py` with one test for each failure [tier:opus]
- [ ] T025 [US4] Add Ctrl+C to `assistant/cli.py`: stop a question, cancel a waiting deletion, or close when idle. Tests in `tests/test_cli_stop.py` [tier:opus]

---

## Phase 7: User Story 5 - Find out what went wrong (P2)

**Goal**: explain any turn from its code.

**Independent Test**: quickstart check 12.

- [ ] T026 [P] [US5] Add the `trace <code>` and `stats` views to `assistant/tracing/report.py`, with success rate, failure reasons, time, retries, fallbacks, blocked messages, tokens, estimated cost and data scanned. Tests in `tests/test_trace_report.py` [tier:sonnet]
- [ ] T027 [US5] Add the `trace` and `stats` commands to `assistant/__main__.py` [tier:haiku]

---

## Phase 8: User Story 6 - Return to earlier chats and reports (P2)

**Goal**: reopen and continue a chat after a restart.

**Independent Test**: quickstart check 13.

- [ ] T028 [US6] Implement `list_chats` and `open_chat` in `assistant/service.py`. They work while blocked. Opening a chat cancels a waiting deletion, and old messages are not sent to the model if the user's brands have changed. Tests in `tests/test_history.py` [tier:opus]
- [ ] T029 [US6] Add `/chats` and `/open <number>` to `assistant/cli.py`. Tests in `tests/test_cli_history.py` [tier:sonnet]

---

## Phase 9: Final checks

- [ ] T030 [P] Create `tests/live/test_live.py`: a few real calls to Gemini and BigQuery, with only the Gemini key, including the scoping checks from research.md [tier:sonnet]
- [ ] T031 [P] Write `README.md`: setup, commands, demo executives, known limits, and that there is no login [tier:haiku]
- [ ] T032 Link `docs/prompts.md` to the files in `prompts/` instead of repeating them [tier:haiku]
- [ ] T033 Install from `requirements.txt` in a new virtual environment and run all tests and the 13 checks in quickstart.md with only a Gemini key. Record the results in `specs/001-cli-assistant/validation.md` [tier:opus]

---

## Dependencies

- Phase 1, then T005, T006 and T007, then T008 to T012 in parallel, then T013
- US1 needs Phase 2. US2 needs T015. US3, US4 and US6 need US2, and share `agent.py`, `service.py` and
  `cli.py`, so they run one after another
- US5 needs only T012 and can run beside US1 to US4, except T027, which needs T016
- Phase 9 comes last

## Parallel examples

- After T007: T008, T009, T010, T011 and T012 together
- During US1: T017, T018 and T026 together with T014

## Implementation strategy

1. Phases 1 and 2, then US1 and US2: the first usable version. Stop and test it on real data
2. US3 and US4: the client's four requirements are complete
3. US5 and US6, then the final checks
