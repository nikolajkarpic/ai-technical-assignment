# Implementation Plan: Agent API and Web Chat

**Branch**: `005-agent-api-web-chat` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/005-agent-api-web-chat/spec.md`, constraints from
[decisions.md](decisions.md)

## Summary

A one-screen web chat on top of the existing agent core. The browser talks to a Next.js server, which signs a
short-lived JWT for the chosen demo executive and forwards requests to a thin FastAPI service. The API verifies
the token, starts each question as a background run in `service.py`, and sends progress and the finished answer
as server-sent events. A run continues when the page is closed, and ends early only through `stop`.

```mermaid
flowchart LR
    B["Browser<br/>one page"] -->|"executive in the path"| N["Next.js server<br/>signs the JWT, forwards"]
    N -->|"JWT, 60 seconds"| A["FastAPI<br/>verifies, holds runs"]
    A -->|"events"| N
    N -->|"events"| B
    A --> C["service.py<br/>all rules"]
    CLI["CLI"] --> C
```

## Technical Context

**Language/Version**: Python 3.11+; TypeScript on Node.js 20.18.1+

**Primary Dependencies**: FastAPI, uvicorn, PyJWT; Next.js 16, React 19, Tailwind 4, shadcn/ui,
react-markdown, jose, smol-toml

**Storage**: the SQLite file of spec 001, no new tables; sessions and runs in memory

**Testing**: pytest with FastAPI's test client (needs httpx) and the existing fake models; Playwright against
the real API with fake models

**Target Platform**: Linux, macOS and Windows; current desktop browsers

**Project Type**: web application (Python API and Next.js front end) on a shared core

**Performance Goals**: first progress step within 2 seconds; next question possible within 2 seconds of Stop

**Constraints**: no safety rules outside the core; no word-by-word answers; no token or secret in the browser;
one API process; works with only a Gemini key

**Scale/Scope**: 3 demo executives, one screen, 11 endpoints

## Constitution Check

| Principle | Result | How |
|---|---|---|
| I. Safety enforced in code | Pass | The API verifies the JWT and builds the `Scope` from it. Everything else goes through `service.py`. No endpoint accepts a user or brand |
| II. Confirmed, owner-scoped deletion | Pass | The core decides on the confirmation. Reload, another chat or an absent page cancels it |
| III. Bounded resilience | Pass | The limits of the core apply. One question per executive. Plain messages when the API is down |
| IV. Traceable by default | Pass | The core writes the same trace. The API logs no message texts or tokens |
| V. Grounded, useful answers | Pass | Unchanged core. Partial and failed answers are marked |
| VI. Simple core, extensible edges | Pass | Three small additions to the core, two new Python files, no new storage |

Checked again after the design: no violations.

## Project Structure

### Documentation (this feature)

```text
specs/005-agent-api-web-chat/
├── spec.md
├── decisions.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
└── contracts/
    ├── api.md
    ├── service.md
    └── web.md
```

### Source Code (repository root)

```text
assistant/
├── service.py         changed: start_for, read_chat, on_message
├── config.py          changed: WEB_JWT_SECRET
├── identity.py        new: verifies the token, returns a Scope
└── api.py             new: endpoints, runs, event stream
web/
├── app/
│   ├── page.tsx
│   └── api/           executives, agent/[executive]/[...path]
├── components/        picker, sidebar, chat, message, deletion card, report panel; ui/ from shadcn
├── lib/               server.ts (sign, read the TOML file), client.ts (requests, events, types)
└── e2e/               Playwright tests
tests/
├── fake_api.py        the real API with fake models and data, for Playwright
├── test_identity.py
├── test_api.py        endpoints and access
└── test_api_runs.py   events, stop, reload, deletion
```

**Structure Decision**: the API is two files next to the CLI, because it is a second thin way into the same
core. The web app has its own folder and its own packages.

## Build order

1. **Foundation**: packages, setting, additions to the core with tests
2. **Parallel**: the API with its tests; the web app shell (picker, forwarding, layout). `contracts/api.md` is
   the agreement between them
3. **By story**: ask and stop, access and switching, deletion, chats and reports
4. **Playwright tests**, then the checks in [quickstart.md](quickstart.md) with only a Gemini key
5. **Ratings** (User Story 5) after spec 003

Building starts after spec 001 has passed its step 1 check. This branch then takes over its last commits first.

## Risks

| Risk | Answer |
|---|---|
| The session for spec 001 also changes `service.py` | Our additions are small. Merge 001 before starting |
| Events are delayed by a proxy in Docker | Tested without Docker only. Spec 006 repeats the test |
| Two tabs of one executive | One run per executive in the API. The second tab gets 409 with the busy chat |

## Complexity Tracking

No violations.
