# Tasks: Langfuse and Evaluation

**Input**: [spec.md](spec.md), [plan.md](plan.md), [decisions.md](decisions.md), [data-model.md](data-model.md),
[contracts/commands.md](contracts/commands.md)

Every problem found gets a test, or a case in `evals/cases/` where a model must judge.

## Phase 1: Foundation

- [X] T001 Test the unclear parts against a running Langfuse: past traces, runs from our own runner, scores. Record the results in research.md [tier:opus]
- [X] T002 `deploy/langfuse/compose.yml`: only what we need, no open ports except the web page, no usage reporting [tier:opus]

## Phase 2: User stories 1, 2 and 3 - Traces in Langfuse, never in the way, without private data (P1)

- [X] T003 [US1] [US2] [US3] `assistant/tracing/export.py`, `start_ms` in `assistant/models.py` and `assistant/tracing/trace.py`, settings in `assistant/config.py`, sending in `assistant/service.py`, closing in `assistant/cli.py` and `assistant/api.py`. Tests in `tests/test_export.py`: same steps as the record, grouping, tags, unknown price, not set up, wrong key, not responding, full queue, closing in time, no names, keys or result rows in what is sent [tier:opus]
- [X] T004 [US1] The `langfuse` command in `assistant/langfuse_setup.py` and `assistant/cli.py`. Tests in `tests/test_langfuse_setup.py`: creates secrets once and never overwrites them, no Docker, start fails [tier:sonnet]

## Phase 3: User stories 5 and 6 - The judge and the verdict (P2)

- [X] T005 [US5] New checks and scores in `evals/judge.py` and `prompts/judge.md`, Gemini as backup, cases with faults in completeness and interpretation in `evals/cases/judge.toml`. Tests in `tests/test_judge.py` [tier:opus]
- [X] T006 [US6] `evals/verdict.py` as in data-model.md. Tests in `tests/test_verdict.py` just above and below every limit [tier:opus]
- [X] T007 [US6] Use both in `evals/__main__.py`: Claude by default and no Gemini search in a Claude run, "not measured" when a model or the database is down, note when results are cut, new lines in `results.jsonl` and old ones still shown. Reword `compare-states`. Tests in `tests/test_evals.py` [tier:opus]

## Phase 4: User story 4 - Runs in Langfuse (P2)

- [X] T008 [US4] `evals/langfuse_runs.py`: copy the cases without duplicates, send each case's traces with the run's details, attach checks and scores, `--compare` as two runs. Works without Langfuse. Tests in `tests/test_langfuse_runs.py` [tier:opus]

## Phase 5: User story 5 - Compare the judge with a person (P2)

- [X] T009 [US5] `evals/review.py`: `review` and `agreement`. Tests in `tests/test_review.py`: interrupted and continued, missing judgments, judge misses an invented figure, changed instructions [tier:opus]
- [X] T010 [US5] Prepare the 20 answers in `evals/review/`: 10 from real runs, 10 with a planted fault, at least 2 for each check [tier:opus]

## Phase 6: Documents and validation

- [X] T011 [P] README.md, `evals/README.md`, `docs/architecture.md`, `docs/prompts.md`, `.env.example`, status in `docs/build-plan.md` [tier:sonnet]
- [X] T012 The checks of quickstart.md, a full run with Claude, and an independent evaluation. Results in `validation.md` [tier:opus]

## Order

T001 → T002 → T003 → T004. T005 and T006 can run next to T003. T007 needs T005 and T006. T008 needs T003 and T007.
T009 needs T005. T010 needs T007 and T009.
