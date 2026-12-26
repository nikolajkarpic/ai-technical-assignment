# Build plan

What we build, in which order, and what can run in parallel. Each spec below goes through Spec Kit.
Requirement numbers refer to `REQUIREMENTS.md`.

**Main rule:** the client's four requirements (safety, deletion, resilience, observability) work in the
CLI before anything else starts.

## Overview

```mermaid
flowchart LR
    S1["<b>001 CLI assistant</b><br/>client's four requirements<br/>+ chat history"] --> GATE{"Step 1<br/>check passes?"}
    GATE --> S2["<b>002 Golden Bucket</b>"]
    GATE --> S4["<b>004 Langfuse and<br/>evaluation</b>"]
    GATE --> S5["<b>005 Agent API and<br/>web chat</b>"]
    S2 --> S3["<b>003 Preferences<br/>and ratings</b>"]
    S3 --> S6["<b>006 Docker and<br/>user guide</b>"]
    S4 --> S6
    S5 --> S6
    S3 --> S7["<b>007 Tone changes</b>"]
    S5 --> S7
    S6 --> FIN["Final check<br/>and submission"]
    S7 --> FIN
```

## Specs

| Spec | Requirements | Needs first | Status |
|---|---|---|---|
| 001 CLI assistant | R2, R3, R5, R7 (local traces), R11, R12 | Nothing | Done, merged |
| 002 Golden Bucket | R1 | 001 | Built and checked, see `specs/002-golden-bucket/validation.md` |
| 003 Preferences and ratings | R4 | 002, because good ratings suggest new trios | Built, see `specs/003-preferences-ratings/validation.md` |
| 004 Langfuse and evaluation | R6, R7 (Langfuse) | 001. The comparison with and without trios needs 002 | Built, see `specs/004-langfuse-evaluation/validation.md`. Missing: a usable judgment of the 20 answers by a person |
| 005 Agent API and web chat | R9 | 001. Rating buttons need 003 | Built: all 23 tasks, see `specs/005-agent-api-web-chat/validation.md` |
| 006 Docker and user guide | R10 | 003, 004, 005 | Built, see `specs/006-docker-user-guide/validation.md` |
| 007 Tone changes | R8 | 003, 005 | Built, see `specs/007-tone-changes/validation.md`. Built before 006, by decision of the project owner |
| 008 Prompt caching | R7 (cost) | 004 | Built and measured, see `specs/008-prompt-caching/validation.md` |
| 009 User memory | R4 (extended) | 007, because both change the same files | Planned in two releases, see `specs/009-user-memory/plan.md`. Release 1 (style notes) is built, see `specs/009-user-memory/validation.md`. Personal definitions are built too, before 006 by decision of the project owner. Learning from repeated styles is not started |

## Spec 001 in detail

**Foundation, first and in order.** The parallel parts depend on it.

1. Project setup: `requirements.txt`, settings from `.env`, demo executives config, tests
2. Shared Pydantic models: user scope, tool inputs and outputs, trace event, failure reasons
3. SQLite tables for chats, messages, reports and blocks

**Four parts in parallel,** in separate files, each with tests that need no network:

| Part | Contents |
|---|---|
| A. Data access | SQL check, limited tables per brand, dry run, cost limit, BigQuery retry, masking of results and errors |
| B. Message safety | Local masking of names and emails, check with rewrite, block after 3 attacks, pause after 5 off-topic messages |
| C. Reports and chats | Save, find, open and delete exactly the confirmed reports, reopen chats |
| D. Models and traces | Model order, skipping models without a key, fallback, local trace file, `trace` and `stats` commands |

**Then in order:**

1. Analyst agent: connects A to D with the prompts, tools, limits and delete approval
2. CLI: executive picker, progress steps, confirmation, plain error messages

**Step 1 check.** Specs 002, 004 and 005 start only after all of these work with only a Gemini key:

- [x] Real questions, follow-ups and a report with action items
- [x] Requests for PII and for another brand, and attacks
- [x] Deletion: confirmed and cancelled. Answered with something else: checked with Claude and offline tests
- [x] Failures: wrong SQL and model down. No data and BigQuery down: checked with offline tests
- [x] All offline tests pass

Results: `specs/001-cli-assistant/validation.md`.

## How we use Spec Kit

For each spec: specify → grill → grill-arch → plan → tasks → triage → implement → review. The grill,
triage, dispatch and review steps start automatically.

- **Inside a spec,** triage groups the tasks into waves, and dispatch runs each wave in parallel.
- **Across specs,** Spec Kit tracks one active spec per folder. To run 002, 004 and 005 at the same
  time, each needs its own branch and Git worktree. This requires a first commit. Without it, they run
  one after another.

## Final check

- [ ] The evaluation passes on the Gemini setup and on the Claude setup
- [ ] The documented setup works on a clean machine
- [x] The example run comes from a real session
- [ ] The diagrams match the code, and "planned" labels are removed
- [x] The technical explanation includes measured costs and times

The technical explanation is written alongside the build.

**If time runs short,** we cut in this order: pattern detection for preferences, web chat polish.
We never cut spec 001, its tests or the setup guide.
