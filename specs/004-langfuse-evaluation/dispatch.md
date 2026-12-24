# Dispatch: Langfuse and Evaluation

Tasks in one wave touch different files. After each wave all offline tests must pass.

## Wave 1
- T001, T002 [tier:opus], together. files: deploy/langfuse/, research.md

## Wave 2
- T003, T004 [tier:opus], one after the other. files: assistant/, tests/test_export.py, tests/test_langfuse_setup.py, tests/conftest.py
- T005, T006 [tier:opus], one after the other. files: evals/judge.py, evals/verdict.py, prompts/judge.md, evals/cases/judge.toml, tests/test_judge.py, tests/test_verdict.py

## Wave 3
- T007 [tier:opus] files: evals/__main__.py, evals/cases/golden_bucket.toml, tests/test_evals.py
- T009 [tier:opus] files: evals/review.py, tests/test_review.py

## Wave 4
- T008 [tier:opus] files: evals/langfuse_runs.py, evals/__main__.py, tests/test_langfuse_runs.py

## Wave 5
- T010 [tier:opus] files: evals/review/
- T011 [tier:sonnet] files: README.md, evals/README.md, docs/, .env.example

## Wave 6
- T012 [tier:opus] files: validation.md

Most expensive if wrong: T003 (private data leaves the application), T006 (a bad version passes).
