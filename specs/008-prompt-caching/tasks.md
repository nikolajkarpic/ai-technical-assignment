# Tasks: Prompt caching

**Input**: [spec.md](spec.md), [plan.md](plan.md), [decisions.md](decisions.md), [data-model.md](data-model.md)

No setup or foundation is needed: everything extends existing files.

## Phase 1: User story 2 - Right costs (P2, first, so that the saving can be measured)

**Independent test**: known tokens give the cost of the price list.

- [ ] T001 [US2] Change `estimate_cost` in `assistant/llm/models.py` to take the usage of a response and price normal, cache-writing and cache-reading tokens. Test in `tests/test_llm.py` with the prices from research.md [tier:sonnet]
- [ ] T002 [US2] Record `cached_tokens` and `cache_write_tokens` per call in `assistant/agent.py`, and add `cached_tokens`, default 0, to `TurnRecord` in `assistant/models.py` and to the sums in `assistant/tracing/trace.py`. Tests in `tests/test_agent.py` and `tests/test_trace.py`: sums, and an old record without the field [tier:sonnet]
- [ ] T003 [US2] Show the cached tokens in the trace and stats views in `assistant/tracing/report.py`, split the usage for Langfuse in `assistant/tracing/export.py` as in data-model.md, and add `cached_share` to `_usage` in `evals/__main__.py`. Tests in `tests/test_trace_report.py`, `tests/test_export.py` and `tests/test_evals.py` [tier:sonnet]

## Phase 2: User story 1 - A message costs less (P1)

**Independent test**: the second call of a turn reads from the cache.

- [ ] T004 [US1] Add the two settings to the analyst in `assistant/agent.py`. Test in `tests/test_agent.py` on the request as it is sent to Claude: the mark is on the last fixed instruction, and no text about the user, brands or examples comes before it [tier:sonnet]

## Phase 3: Validation and documents

- [ ] T005 Run all tests, one live question and `python -m evals pr --judge claude-haiku-5-5`, and write the saving to `specs/008-prompt-caching/validation.md` [tier:sonnet]
- [ ] T006 Update `docs/prompts.md`, `docs/architecture.md`, `docs/build-plan.md` and `evals/README.md` [tier:haiku]

## Order

T001, T002, T003, T004, T005, T006. T001 to T004 share files, so nothing runs in parallel. T004 is the smallest useful part, but
its effect can only be seen with T001 and T002.
