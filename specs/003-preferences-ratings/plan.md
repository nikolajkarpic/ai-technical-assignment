# Implementation Plan: Preferences and Ratings

**Branch**: `003-preferences-ratings` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: `specs/003-preferences-ratings/spec.md`, constraints from [decisions.md](decisions.md)

## Summary

The core loads a user's saved format and depth into the instructions of every question. The agent changes them with one new
tool. Users rate answers through one new method of the core, used by the CLI and the web chat. A rating creates a suggestion from
the answer's trace, and a developer command turns it into a draft example or an unfinished evaluation case. Last, code counts
one-answer style requests and offers once to make a style the default.

## Technical Context

**Language/Version**: Python 3.11+, TypeScript with Next.js

**Primary Dependencies**: no new ones

**Storage**: five new tables and one new column in the existing SQLite file; `golden_bucket/trios.toml`;
`evals/cases/from_ratings.toml`

**Testing**: pytest offline, Playwright with scripted models, live cases in `evals/`

**Performance Goals**: a rating is confirmed within 1 second; preferences add no model call

**Constraints**: works with only a Gemini key; private data masked before storage; no failure in here may stop an answer

**Scale/Scope**: three demo executives and a local trace file

**Start condition**: met. Spec 004 is merged into `main`, and `main` into this branch. `/speckit-analyze` on 2026-12-24 found seven
corrections, all in tasks.md: how the new evaluation rules count unfinished cases and safety, and how comments are masked

## Constitution Check

| Principle | Result | How |
|---|---|---|
| I. Safety enforced in code | Pass | Fixed values only, checked by Pydantic and by the database. The user comes from the session. Comments are masked by our own code and never sent to a model. Suggestions hold no answer or result. Code refuses examples that name a brand. SQL check, brand limits and answer check are unchanged |
| II. Confirmed, owner-scoped deletion | Not affected | A rating can only be changed by its owner |
| III. Bounded resilience | Pass | Every new step catches its own errors. Without preferences the standard style is used |
| IV. Traceable by default | Pass | The tool is a trace step. A rating is linked by the turn ID, and `trace` shows it |
| V. Grounded, useful answers | Pass | Style never removes the period, definitions, brand limits or missing data. No figures are stored as memory |
| VI. Simple core, extensible edges | Pass | One new tool, one new module for suggestions, no dependency. The agent loop does not change |

Checked again after the design: no violations.

## Project Structure

```text
assistant/models.py                 Preferences, Rating, Suggestion; `answer_id` and `offer` in TurnResult
assistant/storage/store.py          the tables, and their reads and writes
assistant/config.py                 `requests_before_offer`
assistant/agent.py                  tool `set_preference`; saved style in the session instructions
assistant/service.py                loads preferences, `rate`, adds the offer
assistant/golden/brands.py          finds brand names in a text or query (new)
assistant/golden/bucket.py          drafts ignored silently, brand check, `not_brands`
assistant/golden/suggestions.py     what to make general, approve, reject (new)
assistant/cli.py                    `/good`, `/bad`, the offer, `suggestions` command
assistant/tracing/report.py         rating in `trace`, number of ratings in `stats`
assistant/api.py                    rating endpoint, rating of stored messages
web/lib/client.ts, web/components/  rating buttons, comment field, the offer
prompts/analyst.md                  how to follow and change a style
golden_bucket/trios.toml            `not_brands` in three samples
evals/                              `preferences.toml`, unfinished cases
docs/                               architecture, prompts, build plan
tests/                              one file per part, see tasks.md
```

**Structure decision**: as in the earlier specs. Everything a user can do goes through `Assistant` in `service.py`.
