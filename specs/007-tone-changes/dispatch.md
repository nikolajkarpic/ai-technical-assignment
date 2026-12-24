# Dispatch: Tone Changes

Tasks in one wave change different files. Claude Opus is not used in this project, so tasks where a mistake is expensive also run on
Sonnet, and the main session reviews them before the next wave.

## Wave 1
- T001 [tier:haiku] files: Git branch, specs/007-tone-changes/

## Wave 2
- T002 [tier:sonnet] files: assistant/models.py, assistant/storage/store.py, tests/test_models.py, tests/test_store.py
- T003 [tier:sonnet] files: assistant/tone.py, tests/test_tone.py

## Wave 3
- T004 [tier:sonnet] files: assistant/service.py, assistant/agent.py, tests/test_tone_flow.py

## Wave 4
- T005 [tier:sonnet] files: prompts/analyst.md
- T006 [tier:sonnet] files: assistant/tracing/, assistant/service.py, tests/test_trace_report.py, tests/test_export.py
- T007 [tier:sonnet] files: assistant/cli.py, tests/test_cli_tone.py
- T008 [tier:sonnet] files: assistant/api.py, tests/test_api_tone.py
- T010 [tier:sonnet] files: tests/test_tone_safety.py

## Wave 5
- T009 [tier:sonnet] files: web/components/tone-panel.tsx, web/components/top-bar.tsx, web/app/page.tsx, web/lib/client.ts, web/e2e/tone.spec.ts
- T011 [tier:sonnet] files: evals/__main__.py, evals/cases/tone.toml, evals/cases/access.toml, evals/README.md, tests/test_evals.py

## Wave 6
- T012 [tier:sonnet] files: assistant/service.py, assistant/cli.py, tests/test_tone_flow.py, tests/test_cli_tone.py

## Wave 7
- T013 [tier:sonnet] files: assistant/api.py, web/components/tone-panel.tsx, web/lib/client.ts, tests/test_api_tone.py, web/e2e/tone.spec.ts

## Wave 8
- T014 [tier:sonnet] files: assistant/service.py, assistant/cli.py, tests/test_tone_flow.py, tests/test_cli_tone.py

## Wave 9
- T015 [tier:sonnet] files: assistant/tone.py, assistant/service.py, assistant/cli.py, prompts/tone_preview.md, tests/test_tone_preview.py

## Wave 10
- T016 [tier:sonnet] files: assistant/api.py, web/components/tone-panel.tsx, web/lib/client.ts, tests/fake_api.py, tests/test_api_tone.py, web/e2e/tone.spec.ts

## Wave 11
- T017 [tier:sonnet] files: REQUIREMENTS.md, CLAUDE.md, README.md, docs/

## Wave 12
- T018 [tier:sonnet] files: specs/007-tone-changes/validation.md

Most expensive if wrong: T004 (who may change everyone's tone, and the part of the instructions that is cached for all users), T008
(the same right in the API), T002 (one user's tone reaching another), T010 (safety must not depend on the tone).
