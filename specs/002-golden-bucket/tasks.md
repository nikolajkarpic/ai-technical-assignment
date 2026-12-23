# Tasks: Golden Bucket

**Input**: [spec.md](spec.md), [plan.md](plan.md), [decisions.md](decisions.md), [data-model.md](data-model.md),
[contracts/bucket.md](contracts/bucket.md)

Tests use European names. Every problem found gets a test, or a case in `evals/cases/` where a model must judge.

## Phase 1: Foundation

- [X] T001 Add the settings from contracts/bucket.md and `examples_timeout_s` to `assistant/config.py` and `.env.example`. Tests in `tests/test_config.py` [tier:haiku]
- [X] T002 [P] Write the six trios in `golden_bucket/trios.toml` as in data-model.md, labelled as samples, with no results and no brand linked to a finding. `tests/test_trios.py` checks offline: all fields, SQL passes the SQL check for the CEO and for Diesel, no private data, no figures in reports [tier:opus]
- [X] T003 [P] Add the `gaps` table with `add_gap` and `list_gaps` to `assistant/storage/store.py`. Tests in `tests/test_gaps.py` [tier:sonnet]

## Phase 2: User stories 1 and 4 - Find examples, also when something fails (P1, P2)

- [X] T004 [US1] [US4] Create `assistant/golden/bucket.py` as in contracts/bucket.md: load and validate trios, search by meaning, fall back to words, time limit, pause after a failure, never raise. Tests in `tests/test_bucket.py` with a fake embedder: status, order, limits, ties, damaged trio, missing file, timeout, no Gemini key [tier:opus]
- [X] T005 [US1] Give the examples to the agent: `examples` in `Deps` and an instructions block in `assistant/agent.py`, marked as reference with the shared definitions stronger. Tests in `tests/test_examples_flow.py`: examples are not stored in the history, their numbers do not count as known figures, an instruction inside a trio changes no access [tier:opus]
- [X] T006 [US1] [US2] Call the bucket in `assistant/service.py` after the safety check, record the trace step, and store a gap when a query worked without an example. Same test file: only the masked, rewritten question is sent, no gap for greetings and saved reports, a stop during the search works, an answer without the bucket [tier:opus]
- [X] T007 [US1] Write `evals/cases/golden_bucket.toml` with at least 20 differently worded and 20 unrelated questions, add the check to `evals/__main__.py`, measure, and set both similarity limits in `assistant/config.py`. Record the results in research.md [tier:opus]

## Phase 3: User story 3 - Defaults instead of many questions (P1)

- [X] T008 [US3] Change `prompts/analyst.md` and `prompts/definitions.md`: how to use examples, default meanings for "best" and "top", state the meaning and the alternative, ask when the period is missing or the answer would change a lot without a default. Update the case `unclear-question` and add cases for the default, the override, the missing period and a period kept from earlier [tier:opus]

## Phase 4: User story 5 - Insight (P2)

- [X] T009 [P] [US5] Add `python -m assistant gaps` to `assistant/cli.py` and show the examples step in `trace`. Tests in `tests/test_gaps.py` and `tests/test_trace_report.py` [tier:sonnet]
- [X] T010 [P] [US5] Add `--compare` to `evals/__main__.py`: the same live cases with and without the bucket, side by side. Tests in `tests/test_evals.py` [tier:sonnet]

## Phase 5: User story 6 - The design (P1)

- [X] T011 [US6] Add a Golden Bucket section to `docs/architecture.md`: finding examples among thousands, where new trios come from, the approval flow of FR-022, rechecking and retiring, and what is local instead. Update the diagram of how the system improves and the sentence that a person approves every lesson [tier:opus]
- [X] T012 [P] Update `docs/prompts.md`, `README.md`, `evals/README.md` and the assignment coverage in `REQUIREMENTS.md` [tier:sonnet]

## Phase 6: Validation

- [ ] T013 Run all tests, `golden --compare` with Claude, and the 11 checks of quickstart.md with only a Gemini key. Record the results in `specs/002-golden-bucket/validation.md` and update `docs/build-plan.md` [tier:opus]

## Order

T001 → T004 → T005 → T006 → T007 → T008. T002 and T003 run next to T001. T009, T010 and T011 need T006.
