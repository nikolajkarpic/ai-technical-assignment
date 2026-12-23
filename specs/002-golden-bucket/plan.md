# Implementation Plan: Golden Bucket

**Branch**: `002-golden-bucket` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: `specs/002-golden-bucket/spec.md`, constraints from [decisions.md](decisions.md)

## Summary

After the safety check, the service looks for up to three analyst examples that resemble the question and gives them to
the analyst agent as reference. The search compares meaning with a Gemini embedding model and falls back to words. The
agent also stops asking about every vague word: it uses defaults, says so, and asks only when the answer would change a
lot. The design explains how the bucket works and grows in production.

## Technical Context

**Language/Version**: Python 3.11+

**Primary Dependencies**: no new ones. PydanticAI's `Embedder` with the Google provider

**Storage**: `golden_bucket/trios.toml`; one new table `gaps` in the existing SQLite file

**Testing**: pytest offline with a fake embedder; live cases in `evals/`

**Performance Goals**: the search ends within 2 seconds, about 0.3 seconds measured

**Constraints**: works with only a Gemini key, and with only a Claude key through words; no figures or private data in
trios; only masked questions leave the computer

**Scale/Scope**: six trios. Thousands are covered by the design only

## Constitution Check

| Principle | Result | How |
|---|---|---|
| I. Safety enforced in code | Pass | Trios are reference only. The SQL check, brand limits, masking and answer check are unchanged and apply after them |
| II. Confirmed, owner-scoped deletion | Not affected | |
| III. Bounded resilience | Pass | Time limit, a pause after a failure, words as backup, and an answer without examples as the last step |
| IV. Traceable by default | Pass | Examples, versions, similarity and method in the trace. Gaps stored masked |
| V. Grounded, useful answers | Pass | Figures only from new queries. Numbers in a trio do not count as known figures |
| VI. Simple core, extensible edges | Pass | One new module behind one method, no new service or dependency |

Checked again after the design: no violations.

## Project Structure

```text
golden_bucket/trios.toml            the six samples
assistant/golden/bucket.py          loading, search by meaning and by words
assistant/config.py                 settings
assistant/storage/store.py          gaps
assistant/service.py                calls the search after the safety check, records gaps
assistant/agent.py                  puts the examples into the instructions
assistant/cli.py                    `gaps` command
prompts/analyst.md, definitions.md  how to use examples; defaults and when to ask
evals/                              `golden_bucket.toml`, `--compare`
docs/architecture.md, prompts.md    the design (user story 6)
tests/test_bucket.py, test_trios.py, test_examples_flow.py, test_gaps.py
```

**Structure decision**: as in spec 001. Spec 005 is built at the same time in `api/` and `web/`, and the service's
functions keep their signatures, so the two do not collide.
