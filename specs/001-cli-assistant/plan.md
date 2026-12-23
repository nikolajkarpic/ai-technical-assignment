# Implementation Plan: CLI Assistant

**Branch**: `001-cli-assistant` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-cli-assistant/spec.md`, constraints from
[decisions.md](decisions.md)

## Summary

A terminal chat in which a demo executive asks questions about their brands. One async entry point,
`service.py`, takes each message through fixed steps: block check, local masking, safety check with
rewrite, analyst agent, output check, storage and trace. The agent is the only part that decides its own
steps. Access limits, deletion and private-data rules are enforced in code.

## Technical Context

**Language/Version**: Python 3.11+

**Primary Dependencies**: PydanticAI v2 (Anthropic and Google), Pydantic v2 and pydantic-settings, sqlglot,
spaCy with `en_core_web_sm`, google-cloud-bigquery, Rich

**Storage**: one SQLite file through `sqlite3`; traces in a local JSON Lines file

**Testing**: pytest, offline with fake models and a fake BigQuery; live checks only with `--live`

**Target Platform**: Linux, macOS and Windows terminal

**Project Type**: CLI application with a reusable core

**Performance Goals**: first progress step within 5 seconds; every question ends within about 2 minutes

**Constraints**: works with only a Gemini key; 6 queries per question; 500 MB per query; no private data in
model input, storage or traces

**Scale/Scope**: one user at a time, 3 demo executives, 4 tables, 6 tools in the design, of which 5 are in
this spec (`set_preference` comes with spec 003)

## Constitution Check

| Principle | Result | How |
|---|---|---|
| I. Safety enforced in code | Pass | SQL is parsed and limited tables are added before BigQuery. Masking runs locally. Scope comes from the session object |
| II. Confirmed, owner-scoped deletion | Pass | Tool approval ends the run. Only the stored list of shown reports is deleted, filtered by owner |
| III. Bounded resilience | Pass | Limits for queries, corrections, requests, time and data. Circuit breaker per service |
| IV. Traceable by default | Pass | One record per turn with a short code, masked before writing |
| V. Grounded, useful answers | Pass | Figures only from query results, definitions given as context, structured replies |
| VI. Simple core, extensible edges | Pass | One agent; a new capability is one more tool. All contracts are Pydantic models |

Checked again after the design below: no violations, so no complexity to justify.

## Project Structure

### Documentation (this feature)

```text
specs/001-cli-assistant/
├── spec.md
├── decisions.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
└── contracts/
    ├── service.md
    ├── tools.md
    └── cli.md
```

### Source Code (repository root)

```text
assistant/
├── config.py          settings from .env, demo executives
├── models.py          shared Pydantic models
├── data/              A
│   ├── sql_guard.py   parses SQL, adds the limited tables
│   └── warehouse.py   dry run, limits, retry, errors, uses bigquery_runner.py
├── safety/            B
│   ├── masking.py     local masking and the output check
│   ├── gate.py        check with rewrite
│   └── blocks.py      counts, blocks and pauses
├── storage/           C
│   └── store.py       SQLite tables and queries
├── llm/               D
│   └── models.py      model order, missing keys, retries, fallback, circuit breaker
├── tracing/           D
│   └── trace.py       turn records, trace and stats commands
├── agent.py           analyst agent, tools, output check
├── service.py         the only entry point
└── cli.py             terminal chat
prompts/               analyst.md, gate.md, definitions.md
executives.toml        demo executives and brands
tests/
bigquery_runner.py     client's file, unchanged
requirements.txt
```

**Structure Decision**: one package with a folder for each part of `docs/build-plan.md` (D6). Parts A to D
import only `config.py` and `models.py`, never each other, so they can be built in parallel.

## Build order

1. **Foundation**: setup, `config.py`, `models.py`, `executives.toml`, table definitions
2. **Parallel**: A data, B safety, C storage, D models and tracing, each with offline tests
3. **Agent**, then **service**, then **CLI**
4. **Step 1 check** from `docs/build-plan.md`, with only a Gemini key

## Complexity Tracking

No violations.
