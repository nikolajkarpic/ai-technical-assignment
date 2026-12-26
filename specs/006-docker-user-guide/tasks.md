# Tasks: Docker Setup and User Guide

**Input**: [plan.md](plan.md), [spec.md](spec.md), [decisions.md](decisions.md), [contracts/compose.md](contracts/compose.md),
[data-model.md](data-model.md), [quickstart.md](quickstart.md)

## Phase 1: Foundation

- [X] T001 Create `deploy/langfuse/setup.py`: write missing secrets at random to the volumes `app-secret` and `langfuse-secrets`, take over values from the environment (`.env.langfuse`), never change a value that exists, print no value. Test in `tests/test_docker.py`
- [X] T002 [P] Read the listen address from the environment in `assistant/api.py`, 127.0.0.1 by default. Test in `tests/test_api.py`
- [X] T003 [P] Create `.dockerignore`: no `.env*`, data, logs, Git, virtual environments, `node_modules` or build output

## Phase 2: User Story 1 - Start everything with one command (P1)

**Independent test**: quickstart checks 1, 2, 3, 6 and 7

- [X] T004 [US1] Create `Dockerfile` for the API, CLI, setup and cases
- [X] T005 [P] [US1] Create `web/Dockerfile`, built from the root, with `executives.toml`, running as a user without special rights
- [X] T006 [US1] Change `deploy/langfuse/compose.yml`: `setup` service, every service reads the created secrets, demo login, messages not shown
- [X] T007 [US1] Create `compose.yml`: project name `retail-langfuse`, include Langfuse, `api`, `chat`, `cli`, volumes, ports on 127.0.0.1, required settings, Google file read-only
- [X] T008 [P] [US1] Add the optional settings to `.env.example`

## Phase 3: User Story 2 - The chat does not depend on Langfuse (P1)

**Independent test**: quickstart checks 1 and 5

- [X] T009 [US2] Check in `compose.yml` that `chat` and `api` wait for `setup` only, and that `docker compose up chat` starts nothing of Langfuse

## Phase 4: User Story 4 - Run it without Docker (P1)

**Independent test**: quickstart checks 9 and 12

- [X] T010 [US4] Take the secrets from the setup service in `assistant/langfuse_setup.py`, and write `.env.langfuse` (mode 0600) only if it is missing. Update `tests/test_langfuse_setup.py`

## Phase 5: User Story 3 - See what happened behind an answer (P2)

**Independent test**: quickstart checks 4 and 8

- [X] T011 [US3] Add a command to `evals/__main__.py` that only copies the cases to Langfuse, with a test, and the `cases` service with a limited number of attempts to `compose.yml`

## Phase 6: User Story 5 - One guide (P2)

**Independent test**: every command in the guide has been run

- [X] T012 [US5] Write `docs/user-guide.md` with all topics of FR-014 and FR-015
- [X] T013 [US5] Shorten the setup in `README.md` and link to the guide

## Phase 7: Finish

- [X] T014 [P] Check the Compose file and build both images in `.github/workflows/ci.yml`
- [X] T015 [P] Update `docs/architecture.md` and `docs/build-plan.md`
- [X] T016 Run all checks of `quickstart.md` and record the results in `specs/006-docker-user-guide/validation.md`

## Dependencies

T001 → T004 → T006 → T007 → T009, T011. T010 needs T006. T012 needs T007, T010 and T011. T016 is last.
In parallel: T001, T002, T003, then T005 and T008 beside T004.

**First usable version**: phases 1 to 3.
