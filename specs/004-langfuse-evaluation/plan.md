# Implementation Plan: Langfuse and Evaluation

**Branch**: `004-langfuse-evaluation` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: `specs/004-langfuse-evaluation/spec.md`, constraints from [decisions.md](decisions.md)

## Summary

When a turn ends, its masked record goes to the local file and, if Langfuse is set up, to a background thread that sends
it there. The judge answers four yes/no checks and gives two scores. Each evaluation run ends with a verdict: passed,
failed or incomplete. Runs, scores and traces are linked in Langfuse. A person judges 20 answers, and the judge only
counts where it agrees with them.

## Technical Context

**Language/Version**: Python 3.11+

**Primary Dependencies**: new: `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`, `langfuse` (only `evals/`)

**Storage**: the local trace file and `evals/results.jsonl` as before; `evals/review/`; Langfuse in Docker

**Testing**: pytest offline with a fake exporter and a local test server; live checks in quickstart.md

**Performance Goals**: at most 0.1 seconds added to an answer; traces visible within 30 seconds

**Constraints**: optional at runtime; closing waits at most 3 seconds; only masked records leave the application

**Scale/Scope**: one developer, a few hundred turns a day

## Constitution Check

| Principle | Result | How |
|---|---|---|
| I. Safety enforced in code | Pass | Only the finished, masked record is sent. No rows, no keys |
| II. Confirmed, owner-scoped deletion | Not affected | |
| III. Bounded resilience | Pass | Limited queue, 5 seconds per request, 3 seconds to close |
| IV. Traceable by default | Pass | The local file is written first, always. Langfuse gets a copy |
| V. Grounded, useful answers | Pass | The judge checks support, completeness and interpretation |
| VI. Simple core, extensible edges | Pass | One new module and three calls in the service |

Checked again after the design: no violations.

## Project Structure

```text
assistant/tracing/export.py     turns a record into spans and sends it
assistant/langfuse_setup.py     the `langfuse` command
assistant/service.py, api.py, cli.py   send after a turn, close at the end
deploy/langfuse/compose.yml     Langfuse for this computer
evals/judge.py, prompts/judge.md       checks, scores, Gemini as backup
evals/verdict.py                rules and result of a run
evals/langfuse_runs.py          cases, runs and scores in Langfuse
evals/review.py, evals/review/  the person's 20 answers and the comparison
```

**Structure decision**: the chat code knows nothing about evaluations, and `evals/` uses the same sender.
