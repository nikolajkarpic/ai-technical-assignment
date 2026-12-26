# Feature Specification: Docker Setup and User Guide

**Feature Branch**: `006-docker-user-guide`

**Created**: 2026-12-26

**Status**: Draft

**Input**: R10 in `REQUIREMENTS.md`. One command starts the web chat, the assistant and the trace viewer (Langfuse), and a guide
explains how to set up and use everything. The client says that Docker "is not a must, just proper setup instructions", so the
setup without Docker stays equally supported.

The main reader is a reviewer at the client: technical, on their own computer, with only a Gemini key and a Google Cloud project.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Start everything with one command (Priority: P1)

A reviewer copies the example settings file, fills in the Google Cloud project and the Gemini key, runs one command and opens
the web chat.

**Why this priority**: it is the shortest way for the client to see the whole prototype.

**Independent Test**: on a computer without earlier data, follow only the guide and ask a question in the web chat.

**Acceptance Scenarios**:

1. **Given** a fresh copy with only the project, the Gemini key and a Google login, **When** the reviewer runs the start command,
   **Then** the web chat, the assistant and the trace viewer start, without another manual step.
2. **Given** the running setup, **When** the reviewer asks a question in the web chat, **Then** they get an answer from live data.
3. **Given** the running setup, **When** the reviewer starts the command line chat in Docker, **Then** it offers the same
   executives, and the chats and reports made in the web chat in Docker.
4. **Given** saved chats, reports, preferences and tones, **When** the setup is stopped, rebuilt and started again, **Then** all of
   them are still there.

---

### User Story 2 - The chat does not depend on the trace viewer (Priority: P1)

The trace viewer is large and slow to start. The reviewer can already chat, and a problem with it never reaches the chat.

**Why this priority**: tracing must never affect an answer (constitution, principle IV).

**Independent Test**: ask questions while the trace viewer is starting, after stopping it, and without ever starting it.

**Acceptance Scenarios**:

1. **Given** a first start, **When** the trace viewer is still starting, **Then** the web chat already answers questions.
2. **Given** a running setup, **When** the trace viewer stops or fails, **Then** questions are answered as before, and their traces
   are still in the local trace file.
3. **Given** a computer with little memory, **When** the reviewer starts only the chat, as the guide describes, **Then** it works
   completely without the trace viewer.

---

### User Story 3 - See what happened behind an answer (Priority: P2)

The trace viewer is ready to use: its project, keys, login and the evaluation cases are there.

**Why this priority**: observability is one of the client's four prototype requirements, but the local trace commands already cover it.

**Independent Test**: on a first start, wait until the trace viewer is ready, log in as the guide says, find the trace of a new
answer by its code and open the evaluation cases.

**Acceptance Scenarios**:

1. **Given** a first start, **When** the trace viewer is ready, **Then** the project, its keys, a login and the evaluation cases
   exist, without a manual step.
2. **Given** a ready trace viewer, **When** a question is answered, **Then** its trace is found there by the code below the answer.
3. **Given** a trace viewer that was set up earlier with the existing command, **When** the new setup starts, **Then** it uses the
   same passwords and data.

---

### User Story 4 - Run it without Docker (Priority: P1)

A reviewer without Docker follows the documented steps and uses the command line chat, and the web chat if they want.

**Why this priority**: the client requires a command line chat and does not require Docker.

**Independent Test**: on a clean computer without Docker, follow only the guide.

**Acceptance Scenarios**:

1. **Given** no Docker, **When** the reviewer follows the steps, **Then** the command line chat and the web chat work, with only a
   Gemini key and without the trace viewer.

---

### User Story 5 - One guide for everything (Priority: P2)

A reviewer or executive finds in one place how to set up, use and troubleshoot the assistant.

**Why this priority**: setup instructions are a deliverable. Most of the content exists, but is spread out.

**Independent Test**: someone who has not seen the project completes each task in the guide, using only the guide.

**Acceptance Scenarios**:

1. **Given** the guide, **When** a reader looks for setup, starting and stopping, memory needs, the command line chat, the web chat,
   switching executives, traces, evaluation or a common problem, **Then** each has its own section.
2. **Given** a problem listed in the guide, **When** the reader follows its solution, **Then** the problem is gone.

### Edge Cases

- A setting is both in `.env` and in the environment: the environment wins.
- A required setting is missing: the chat says in plain language which one and how to fix it.
- The Google login is missing, expired or a service account key: the first two give a clear message, and the third works.
- The models or BigQuery cannot be reached: the setup still starts, and the chat explains the problem as it does today.
- A port is already in use: the guide says how to choose another.
- The setup with and without Docker are started together: the guide says that the ports clash.
- The evaluation cases cannot be copied because the trace viewer is slow: this is tried again, and never affects the chat.
- The setup is started again: passwords, data and evaluation cases stay, and nothing is duplicated.
- The reader wants to delete everything: the guide gives the command and says that chats and reports are lost.

## Requirements *(mandatory)*

### Functional Requirements

**Starting and stopping**

- **FR-001**: One command MUST start the web chat, the assistant and the trace viewer.
- **FR-002**: Before it, the user MUST only have to provide a Google Cloud project, a Google login and at least a Gemini key.
  Every other password, key and secret MUST be created automatically, at random, on the first start, and kept for later starts.
  The only exception is the login of the trace viewer (FR-002b).
- **FR-002a**: Every setting MUST be accepted from the `.env` file or as an environment variable of the start command. If both
  exist, the environment variable MUST win. Without a `.env` file, environment variables alone MUST be enough.
- **FR-002b**: The trace viewer MUST have a fixed demo login, written in the guide. The user MUST be able to choose another password
  before the first start. The web chat needs no login.
- **FR-003**: The command line chat MUST also run in Docker, with the same chats, reports and settings as the web chat there.
- **FR-004**: It MUST be possible to start only the chat, without the trace viewer.
- **FR-005**: Chats, reports, preferences, ratings, tones and local traces MUST survive a stop, a restart and a rebuild.
  They MUST be kept separate from the data of the setup without Docker.
- **FR-006**: The setup without Docker MUST keep working for the command line and web chat, without the trace viewer.

**Trace viewer**

- **FR-007**: The project, keys, login and evaluation cases MUST be set up automatically, and again without duplicates.
- **FR-008**: The chat MUST NOT wait for the trace viewer to start, and MUST work the same when it is slow, failing or stopped.
- **FR-009**: Passwords and data of a trace viewer set up earlier with the existing command MUST keep working.

**Safety**

- **FR-010**: Model keys and Google credentials MUST be passed in when starting. They and the created secrets MUST NOT be in an
  image, the repository or the output of the setup. The demo login (FR-002b) is the only password in the repository.
- **FR-011**: Everything MUST be reachable only from the user's own computer.
- **FR-012**: The web app MUST NOT receive the model keys or Google credentials.
- **FR-013**: All safety rules MUST be the same with and without Docker.

**Guide**

- **FR-014**: The guide MUST cover setup, starting and stopping, memory needs, the command line chat, the web chat, switching
  executives, traces, evaluation, deleting all data and common problems.
- **FR-015**: The guide MUST say that there is no login, and that anyone who starts the prototype can choose any executive.
- **FR-016**: Every command in the guide MUST have been run as written.

## Success Criteria *(mandatory)*

- **SC-001**: On a computer without earlier data, a reviewer gets a first answer in the web chat with at most five steps.
- **SC-002**: The web chat is usable before the trace viewer is ready, in every first start.
- **SC-003**: With the trace viewer stopped, 100% of the offline tests pass and a live question is answered.
- **SC-004**: After a stop, rebuild and start, no chat, report or saved setting is lost.
- **SC-005**: A search of the images and the repository finds no key, password or credential, except the demo login.
- **SC-006**: Everything works with only a Gemini key.

## Clarifications

### Session 2026-12-26

- Q: Should chats and reports made in Docker also appear when the assistant runs without Docker? → A: No. Docker keeps its own
  data, shared by the web chat and the command line chat in Docker. The guide says so.

- Q: Should it work out of the box with one command, and accept environment variables? → A: Yes to both (project owner). See
  FR-001, FR-002 and FR-002a.

- Q: How are the internal passwords created, and how does an evaluator log in? → A: `docker compose up` creates them at random on the
  first start. The trace viewer has a fixed demo password in the guide. The project owner accepts this exception to "no
  credentials committed", because the trace viewer is reachable only from the user's own computer and its traces are masked.

Settled from the existing requirements and code, without a question:

- The start command includes the trace viewer (R10.1). Starting only the chat is the documented alternative.
- The existing command that starts only the trace viewer stays, for people who run the assistant without Docker.
- The Google login can be the user's own login or a service account key, as today.

## Assumptions

- The user has Docker with Compose, or Python and Node.js for the setup without it.
- This is for one person on one computer. Hosting it for others is part of the production design only.
- A first start needs internet access and takes several minutes, mostly for the trace viewer.

## Notes for plan

- `deploy/langfuse/compose.yml` and `python -m assistant langfuse` exist, with random passwords in `.env.langfuse`. Its Compose
  project is `retail-langfuse`: data volumes belong to that name.
- The API listens on 127.0.0.1 only (`assistant/api.py`), which is not reachable from another container.
- The web app reads `executives.toml` one folder above `web/`, and accepts `AGENT_API_URL`.
- `evals/langfuse_runs.py` already copies the cases and writes only what changed, but only as part of an evaluation run.
