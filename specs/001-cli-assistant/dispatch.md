# Dispatch: CLI Assistant

Tasks in one wave do not depend on each other and touch different files. After each wave, all offline
tests must pass before the next one starts.

## Wave 1
- T001 [tier:sonnet] files: requirements.txt, pytest.ini, .env.example, assistant/**/__init__.py

## Wave 2
- T002 [tier:haiku] files: executives.toml
- T003 [tier:sonnet] files: prompts/definitions.md
- T004 [tier:sonnet] files: prompts/analyst.md, prompts/gate.md
- T005 [tier:sonnet] files: assistant/models.py, tests/test_models.py

## Wave 3
- T006 [tier:opus] files: assistant/config.py, tests/test_config.py

## Wave 4
- T007 [tier:sonnet] files: tests/conftest.py

## Wave 5
- T008 [tier:opus] files: assistant/data/sql_guard.py, tests/test_sql_guard.py
- T009 [tier:opus] files: assistant/safety/masking.py, tests/test_masking.py
- T010 [tier:opus] files: assistant/storage/store.py, tests/test_store.py
- T011 [tier:sonnet] files: assistant/llm/models.py, tests/test_llm.py
- T012 [tier:sonnet] files: assistant/tracing/trace.py, tests/test_trace.py

## Wave 6
- T013 [tier:opus] files: assistant/data/warehouse.py, tests/test_warehouse.py
- T017 [tier:opus] files: assistant/safety/blocks.py, tests/test_blocks.py
- T018 [tier:opus] files: assistant/safety/gate.py, tests/test_gate.py
- T026 [tier:sonnet] files: assistant/tracing/report.py, tests/test_trace_report.py

## Wave 7
- T014 [tier:opus] files: assistant/agent.py, tests/test_agent.py

## Wave 8
- T015 [tier:opus] files: assistant/service.py, tests/test_service.py

## Wave 9
- T016 [tier:sonnet] files: assistant/cli.py, assistant/__main__.py, tests/test_cli.py
- T019 [tier:opus] files: assistant/service.py, tests/test_safety_flow.py

## Wave 10
- T020 [tier:opus] files: assistant/agent.py, tests/test_agent_reports.py
- T027 [tier:haiku] files: assistant/__main__.py

## Wave 11
- T021 [tier:opus] files: assistant/service.py, tests/test_deletion_flow.py

## Wave 12
- T022 [tier:sonnet] files: assistant/cli.py, tests/test_cli_reports.py
- T023 [tier:opus] files: assistant/agent.py, tests/test_limits.py

## Wave 13
- T024 [tier:opus] files: assistant/service.py, tests/test_failures.py

## Wave 14
- T025 [tier:opus] files: assistant/cli.py, tests/test_cli_stop.py
- T028 [tier:opus] files: assistant/service.py, tests/test_history.py

## Wave 15
- T029 [tier:sonnet] files: assistant/cli.py, tests/test_cli_history.py

## Wave 16
- T030 [tier:sonnet] files: tests/live/test_live.py
- T031 [tier:haiku] files: README.md
- T032 [tier:haiku] files: docs/prompts.md

## Wave 17
- T033 [tier:opus] files: specs/001-cli-assistant/validation.md
