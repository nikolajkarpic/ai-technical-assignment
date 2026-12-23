# Dispatch: Agent API and Web Chat

The project owner decided on 2026-12-23 to start before the last check of spec 001 (T033). Fixes from that check
are merged into this branch when they arrive.

Tasks in one wave do not depend on each other and touch different files. After each wave, all offline tests must
pass, and from wave 2 on the web app must build. The API is finished before the first browser test, so that no
browser test runs while `assistant/api.py` is being changed.

## Wave 1
- T001 [tier:sonnet] files: requirements.txt, .env.example, .gitignore
- T002 [tier:sonnet] files: web/ (new app, no root files)

## Wave 2
- T003 [tier:opus] files: assistant/service.py, tests/test_service_api.py
- T004 [tier:opus] files: assistant/config.py, assistant/identity.py, tests/test_identity.py
- T006 [tier:opus] files: web/lib/server.ts, web/app/api/**
- T007 [tier:sonnet] files: web/lib/client.ts

## Wave 3
- T005 [tier:opus] files: assistant/api.py, tests/test_api.py
- T010 [tier:sonnet] files: web/components/message.tsx

## Wave 4
- T008 [tier:sonnet] files: tests/fake_api.py
- T009 [tier:opus] files: assistant/api.py, tests/test_api_runs.py
- T011 [tier:sonnet] files: web/components/chat.tsx, web/components/picker.tsx, web/app/page.tsx

## Wave 5
- T016 [tier:opus] files: assistant/api.py, tests/test_api_deletion.py
- T017 [tier:sonnet] files: web/components/report-panel.tsx

## Wave 6
- T019 [tier:sonnet] files: assistant/api.py, tests/test_api_history.py

## Wave 7
- T012 [tier:sonnet] files: web/playwright.config.ts, web/e2e/ask.spec.ts, web/package.json
- T013 [tier:opus] files: tests/test_api_access.py

## Wave 8
- T014 [tier:sonnet] files: web/components/top-bar.tsx, web/app/page.tsx, web/e2e/switch.spec.ts

## Wave 9
- T015 [tier:sonnet] files: web/components/deletion-card.tsx, web/components/chat.tsx, web/e2e/delete.spec.ts

## Wave 10
- T018 [tier:sonnet] files: web/components/sidebar.tsx, web/app/page.tsx, web/e2e/history.spec.ts

## Wave 11
- T021 [tier:sonnet] files: README.md, docs/architecture.md, docs/build-plan.md, CLAUDE.md
- T022 [tier:sonnet] files: evals/**

## Wave 12
- T023 [tier:opus] files: specs/005-agent-api-web-chat/validation.md

## Not scheduled
- T020: waits for spec 003
