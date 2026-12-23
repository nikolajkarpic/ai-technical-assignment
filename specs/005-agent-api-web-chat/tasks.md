# Tasks: Agent API and Web Chat

**Input**: Design documents from `specs/005-agent-api-web-chat/`

**Prerequisites**: plan.md, spec.md, decisions.md, research.md, data-model.md, contracts/

**Tests**: included (D4). Python tasks include their pytest tests, offline and without keys. Playwright tests
run against the real API with fake models.

**Organization**: grouped by user story. Identity checks come in Phase 2, because no story may run without them.

**Start condition**: the project owner decided on 2026-12-23 to start before the last check of spec 001 (T033).
Its fixes are merged into this branch when they arrive.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story the task belongs to

## Phase 1: Setup

- [X] T001 Add fastapi 0.168.4, uvicorn 0.58.0, pyjwt 2.15.1 and httpx 0.29.0 to `requirements.txt`, `WEB_JWT_SECRET` to `.env.example`, and `web/node_modules`, `web/.next` and Playwright output to `.gitignore`. All existing tests must still pass [tier:sonnet]
- [X] T002 [P] Create the Next.js app in `web/` with TypeScript, Tailwind and shadcn/ui, versions from research.md R7, a committed `web/package-lock.json`, and `npm start` and `npm run dev` listening on 127.0.0.1 only. Add only shadcn components that a later task uses [tier:sonnet]

---

## Phase 2: Foundation (blocks all stories)

- [X] T003 Add `start_for(scope)`, `read_chat(session, chat_id)` and the optional `on_message` to `assistant/service.py`, as in contracts/service.md. `start(user_id)` uses `start_for`. `read_chat` changes nothing: a running question and a waiting deletion stay. A failing `on_message` never affects the turn. Tests in `tests/test_service_api.py` [tier:opus]
- [X] T004 [P] Add `web_jwt_secret` to `assistant/config.py` and implement `assistant/identity.py`: verify HS256 only, require `iss` = `retail-web`, `aud` = `retail-agent-api`, `sub`, `iat` and `exp`, reject a lifetime above 60 seconds, and build the existing `Scope` from the claims. Reject a secret below 32 characters. Tests in `tests/test_identity.py`: missing, malformed, changed, expired, wrong secret, `alg: none`, other algorithm, wrong issuer or audience, no brands, both `all_brands` and `brands`, and no token or secret in errors and logs [tier:opus]
- [X] T005 Create `assistant/api.py`: app with `python -m assistant.api` on 127.0.0.1:8000 and one worker, `UserState` per verified user (data-model.md), a new session when the scope in the token differs from the session's, `GET /health`, `GET /status`, the error bodies from contracts/api.md without repeating input, a body size limit, and stopping all runs at shutdown. It starts even if the setup has problems, but not without a valid secret. Tests in `tests/test_api.py`: 401 for every endpoint except `/health`, and changed brands give a new session (needs T003, T004) [tier:opus]
- [X] T006 [P] Implement `web/lib/server.ts` and the routes `web/app/api/executives/route.ts` and `web/app/api/agent/[executive]/[...path]/route.ts` as in contracts/web.md: read `executives.toml` and only `WEB_JWT_SECRET` from the root `.env`, sign a 60-second token for each request, forward method, path, JSON body and `request.signal`, pass event streams on without buffering, require JSON and a matching `Origin` for changes, 404 for an unknown executive, 502 with a plain message if the API is down. Mark the file as server-only. The path must not be able to leave the API's address (needs T002) [tier:opus]
- [X] T007 [P] Create `web/lib/client.ts`: types for the models in `contracts/api.md`, a request function that turns every error into a plain message, a function that follows a run with `EventSource`, starts over on each connection and closes on `result`, and the executive and chat number in `sessionStorage` (needs T002) [tier:sonnet]
- [X] T008 Create `tests/fake_api.py`: the real API with scripted models, a fake BigQuery runner and a temporary database, reusing `tests/conftest.py`. Fixed questions give an answer with a table, a slow answer, a question with choices, a report, a deletion list and a failure (needs T005) [tier:sonnet]

**Checkpoint**: only a valid token gets in, and the page can reach the API.

---

## Phase 3: User Story 1 - Ask questions in the browser (P1) 🎯 MVP

**Goal**: ask, follow progress, see formatted answers, and stop.

**Independent Test**: quickstart checks 1 to 6.

- [X] T009 [US1] Add runs to `assistant/api.py`: `POST /chats`, `POST /chats/{chat_id}/messages`, `GET /runs/{run_id}/events` and `POST /runs/{run_id}/stop`. One run per user across all chats, 409 with the busy chat, a run survives a closed stream, a stream starts from the first event, `result` comes exactly once and last. A message to another chat than the session's opens that chat first. Tests in `tests/test_api_runs.py`, including two requests at the same moment, stop just as the answer arrives, a stream opened after the end, and another user's `run_id` (needs T005) [tier:opus]
- [X] T010 [P] [US1] Create `web/components/message.tsx`: each kind of `TurnResult` as in contracts/web.md, with `react-markdown` and `remark-gfm`, readable tables, no raw HTML, no images, links as text, choices as buttons, a "What is missing" box, failure codes, and the note for hidden private data (needs T007) [tier:sonnet]
- [X] T011 [US1] Create `web/components/chat.tsx`, `web/components/picker.tsx` and `web/app/page.tsx`: first screen with brands and "Demo: this is not a login", example questions, message box with a 2,000 character limit, progress steps in a polite live region, Stop, masked own message, and picking up a running question after a reload from `/status` (needs T006, T007, T010) [tier:sonnet]
- [X] T012 [US1] Set up Playwright in `web/playwright.config.ts` to start `tests/fake_api.py` and the web app on free ports, with `web/e2e/ask.spec.ts`: ask and see a table, click a choice, stop, reload while running, and a masked name (needs T008, T009, T011) [tier:sonnet]

**Checkpoint**: the web chat answers questions.

---

## Phase 4: User Story 2 - Each executive sees only their own data (P1)

**Goal**: switching is clean, and nobody reaches another executive's data.

**Independent Test**: quickstart check 9 and the direct access checks.

- [X] T013 [P] [US2] Add access tests to `tests/test_api_access.py`: for every endpoint with a number, another user's item gives the same answer as one that does not exist; a message claiming to be the CEO changes nothing; a user blocked in the core sees the reason and can still read; the limits of SC-001 (needs T009, T016, T019) [tier:opus]
- [X] T014 [US2] Add the executive menu to `web/components/top-bar.tsx` and `web/app/page.tsx`: switching starts a new chat and removes everything of the previous executive, also answers that arrive late. A run of the previous executive goes on. Test in `web/e2e/switch.spec.ts`, including a new tab that asks again (needs T012) [tier:sonnet]

---

## Phase 5: User Story 3 - Delete reports with a clear confirmation (P1)

**Goal**: see the list, then confirm or cancel with buttons.

**Independent Test**: quickstart checks 7 and 8.

- [X] T015 [US3] Create `web/components/deletion-card.tsx` and use it in `web/components/chat.tsx`: number, titles, "permanent", Confirm and Cancel, a number field above 10 reports, buttons off after the first press, focus on the card and not on Confirm. Test in `web/e2e/delete.spec.ts`: cancel, confirm, reload while waiting, typed message instead (needs T014, T016) [tier:sonnet]
- [X] T016 [US3] Add `POST /deletions/{request_id}` to `assistant/api.py`, accepting only `yes`, `no` or a number of up to 6 digits, and cancel a list when a run ends without followers. A repeated stream offers a list only while it waits. Tests in `tests/test_api_deletion.py`: confirm, cancel, twice, wrong number, 11 reports, old request, other user, nobody following, new message, chat opened (needs T009) [tier:opus]

---

## Phase 6: User Story 4 - Return to earlier chats and reports (P2)

**Goal**: the sidebar lists chats and reports, and both can be opened.

**Independent Test**: quickstart checks 5 and 10.

- [X] T017 [P] [US4] Create `web/components/report-panel.tsx`: title, date in local time, incomplete mark, formatted text, Copy and Close, beside the chat (needs T010) [tier:sonnet]
- [X] T018 [US4] Create `web/components/sidebar.tsx` and connect it in `web/app/page.tsx`: new chat, all chats, all reports, empty texts, loaded again after each result and deletion. While a question runs elsewhere, a chat can be read, sending is off, and the busy chat can be opened or stopped. An open report closes when it is deleted. Test in `web/e2e/history.spec.ts` (needs T015, T017, T019) [tier:sonnet]
- [X] T019 [US4] Add `GET /chats`, `POST /chats/{chat_id}/open`, `GET /reports` and `GET /reports/{report_id}` to `assistant/api.py`. Opening uses `read_chat`, cancels a waiting deletion and never stops a run. All work while the user is blocked. 503 if the database cannot be read. Tests in `tests/test_api_history.py`, including a chat started in the CLI and a chat held with other brands (needs T016) [tier:sonnet]

---

## Phase 7: User Story 5 - Rate answers (P3)

**Waits for spec 003.** Until then, no rating buttons are shown.

- [ ] T020 [US5] Add the rating endpoint to `assistant/api.py` and the buttons with a comment to `web/components/message.tsx`, as defined by spec 003. Tests in `tests/test_api_ratings.py` (needs spec 003) [tier:sonnet]

---

## Phase 8: Polish

- [X] T021 [P] Update `README.md`, `docs/architecture.md`, `docs/build-plan.md` and `CLAUDE.md`: how to start the web chat, that choosing an executive is not a login, the single API process, and no "planned" label on what is built [tier:sonnet]
- [X] T022 [P] Add cases for web access and deletion to `evals/` where they differ from the CLI, as `evals/README.md` asks, or note there why the API tests cover them [tier:sonnet]
- [X] T023 Run all tests and the 12 checks in quickstart.md with only a Gemini key, including keyboard use, the 2-second goals (SC-003, SC-004) and the page with the API stopped. Record the results in `specs/005-agent-api-web-chat/validation.md` [tier:opus]

---

## Dependencies

```mermaid
flowchart LR
    F["Phase 1 and 2<br/>T001 to T008"] --> R["US1 API<br/>T009"]
    F --> W["US1 page<br/>T010, T011"]
    R --> D["US3 API<br/>T016"] --> H["US4 API<br/>T019"] --> A["US2 access tests<br/>T013"]
    R --> E["T012"]
    W --> E --> S["US2 page<br/>T014"] --> C["US3 page<br/>T015"] --> B["US4 page<br/>T017, T018"]
    D --> C
    H --> B
    A --> P["Polish<br/>T021 to T023"]
    B --> P
```

The API tasks change one file, `assistant/api.py`, so they run one after another. The same goes for the page
tasks and `web/app/page.tsx`. The API line and the page line run next to each other.

## Implementation strategy

1. **MVP**: Phases 1 to 3. The web chat answers questions with all rules of the core.
2. Then US2, US3 and US4, each with its browser test.
3. US5 only after spec 003. T023 does not wait for it.
