# Implementation Plan: Tone Changes

**Branch**: `007-tone-changes` | **Date**: 2026-12-24 | **Spec**: [spec.md](spec.md)

**Input**: `specs/007-tone-changes/spec.md`, constraints from [decisions.md](decisions.md)

## Summary

The core reads the user's personal tone, or else the live company-wide one, when a turn starts, and adds it to the instructions
as style only. Users change tones through new methods of the core, used by a `/tone` command and a tone panel in the web chat.
Company-wide changes are kept as versions, so the CEO can restore one. A preview rewrites one fixed example with one model call.

## Technical Context

**Language/Version**: Python 3.11+, TypeScript with Next.js

**Primary Dependencies**: no new ones

**Storage**: two new tables in the existing SQLite file. Created at the next start, no migration of existing data

**Testing**: pytest offline, Playwright with scripted models, live cases in `evals/`

**Performance Goals**: a change is live for the next message; tones add no model call to an answer; a preview ends within 25 seconds

**Constraints**: works with only a Gemini key, without Docker and Langfuse; no failure in here may stop an answer; the part of
the instructions that all users share does not change, so its cache keeps working

**Scale/Scope**: three demo executives, a few versions a month

**Start condition**: the build plan puts spec 006 (Docker and user guide) first

## Constitution Check

| Principle | Result | How |
|---|---|---|
| I. Safety enforced in code | Pass, with a note | The right to change the company-wide tone comes from the session. Tones are checked for private data before they are saved or sent to a model. SQL check, brand limits and answer check do not depend on the tone. Note 1 below |
| II. Confirmed, owner-scoped deletion | Not affected | The list and the confirmation are made by code. A personal tone can only be read and changed by its owner |
| III. Bounded resilience | Pass | If the tone cannot be read, the built-in one is used. The preview has a time limit and one attempt at rewriting |
| IV. Traceable by default | Pass | Each record names the tone and version used. A preview writes its own record |
| V. Grounded, useful answers | Pass | A tone is not a source for figures. It never removes the period, definitions, brands covered or missing data. Checked by the evaluation (decision 5) |
| VI. Simple core, extensible edges | Pass | No new tool, dependency or agent for answers. The preview is one plain model call |

**Note 1: a tone skips the adversarial check.** Chat messages pass it, but a tone is not a message. A user could write
instructions in a personal tone that the check would refuse in the chat. The controls in code still apply, and a personal tone
reaches only its author. The tone is marked as style only, and the evaluation includes attacks. Checking a tone with a model when
it is saved was rejected in decision 5. Results that the CEO writes in a tone are an accepted risk (decision 4).

Checked again after the design: no violations.

## Project Structure

```text
assistant/models.py             Tone, ToneVersion, ToneView; `tone` in TurnRecord
assistant/storage/store.py      the two tables, and their reads and writes
assistant/tone.py               check of a tone text, the fixed example, the preview call (new)
assistant/service.py            reads the tone for a turn; view, change, restore and preview
assistant/agent.py              tone section in the instructions, after the shared part
assistant/cli.py                `/tone`, help text
assistant/api.py                tone endpoints, 403
assistant/tracing/              tone in `trace` and in the export
web/lib/client.ts               calls and types
web/components/tone-panel.tsx   the panel (new)
web/components/top-bar.tsx      button that opens it
web/app/page.tsx                shows it where the report panel is shown
prompts/analyst.md              order of styles; where to change a tone
prompts/tone_preview.md         instructions for the preview (new)
evals/                          `tone.toml`, fields `personal_tone` and `company_tone`
tests/                          one file per part, see tasks.md
```

**Structure decision**: as in the earlier specs. Everything a user can do goes through `Assistant` in `service.py`.

## Documents to change with the code

| File | Change |
|---|---|
| `REQUIREMENTS.md`, R8.4 | The tone comes from the assistant's own database, not from Langfuse |
| `docs/architecture.md` | A tone change is live at once and does not wait for the evaluation. Remove the tone from Langfuse in both diagrams and from the list of changes that need an evaluation |
| `docs/prompts.md` | The tone section and the preview call |
| `docs/build-plan.md` | Status |
| User guide (spec 006) | How to change a tone, and that results do not belong in one |
