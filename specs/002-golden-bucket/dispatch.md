# Dispatch: Golden Bucket

Tasks in one wave touch different files. After each wave all offline tests must pass.

## Wave 1
- T001 [tier:haiku] files: assistant/config.py, .env.example, tests/test_config.py
- T002 [tier:opus] files: golden_bucket/trios.toml, tests/test_trios.py
- T003 [tier:sonnet] files: assistant/storage/store.py, tests/test_gaps.py

## Wave 2
- T004 [tier:opus] files: assistant/golden/, tests/test_bucket.py
- T011 [tier:opus] files: docs/architecture.md

## Wave 3
- T005, T006 [tier:opus], one after the other. files: assistant/agent.py, assistant/service.py, tests/test_examples_flow.py

## Wave 4
- T007 [tier:opus] files: evals/, assistant/config.py, research.md
- T009 [tier:sonnet] files: assistant/cli.py, assistant/tracing/, tests/test_gaps.py, tests/test_trace_report.py

## Wave 5
- T008 [tier:opus] files: prompts/, evals/cases/
- T010 [tier:sonnet] files: evals/__main__.py, tests/test_evals.py

## Wave 6
- T012 [tier:sonnet] files: docs/prompts.md, README.md, evals/README.md, REQUIREMENTS.md

## Wave 7
- T013 [tier:opus] files: validation.md, docs/build-plan.md

Most expensive if wrong: T005 and T006 (private data, access), T008 (changes how every answer starts).
