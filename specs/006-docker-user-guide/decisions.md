# Decisions: Docker Setup and User Guide

From the project owner's answers on 2026-12-26 (1, 2 and 4) and from the existing code and tests (3, 5 to 9). The plan must follow them.

## 1. Plain `docker compose up`, no Makefile

- **Decision**: a `compose.yml` in the root of the repository. Settings come from `.env` or the environment, and the environment wins.
- **Why**: it is what a reviewer expects, needs no other tool and is the same on every system.
- **Rejected**: a Makefile, because it only wraps one command and `make` is often missing on Windows. A start script, because
  plain `docker compose up` would then fail on a fresh copy.

## 2. A setup container creates the secrets, once

- **Decision**: a short-lived `setup` service writes random secrets to Docker volumes, if they are not there yet. The other
  services read them when they start. Values in an existing `.env.langfuse` are taken over.
- **Why**: no manual step and no password in the repository. Tested: a second start keeps the values.
- **Rejected**: fixed passwords in `compose.yml`, except for the login in decision 4.

## 3. One source for the Langfuse secrets

- **Decision**: `python -m assistant langfuse` uses the same setup service, and then copies the values to `.env.langfuse`
  if that file does not exist. It no longer creates them itself.
- **Why**: with two sources, starting with Docker first and with the command later would give two sets of passwords for one database.

## 4. A fixed demo login for Langfuse

- **Decision**: `developer@example.com` with the password `retail-demo`. `LANGFUSE_LOGIN_PASSWORD` changes it before the first start.
- **Why**: the evaluator must be able to log in without searching. Langfuse listens on this computer only, and its traces are masked.
- **Accepted exception** to "credentials MUST NOT be committed" in the constitution.

## 5. Extend the existing Langfuse file

- **Decision**: the root file includes `deploy/langfuse/compose.yml` and keeps the project name `retail-langfuse`. Its services keep
  their names, `web` and `worker`. Ours are `chat` (web app), `api` and `cli`.
- **Why**: existing data stays. With another project name, two databases could open the same data at once and damage it.

## 6. The chat never waits for Langfuse

- **Decision**: `chat` needs `api`, and `api` needs only `setup`. The evaluation cases are copied by a separate short-lived service
  that waits for Langfuse and tries again a few times.
- **Why**: FR-008. `docker compose up chat` therefore also starts the chat without Langfuse.

## 7. Google login as a read-only file

- **Decision**: the file of `gcloud auth application-default login`, or the one in `GOOGLE_APPLICATION_CREDENTIALS`, is mounted
  read-only into `api` and `cli` only. A missing file: see decision 9.
- **Limit**: on Windows, the path must be set in `.env`, because the default is the one of Linux and macOS.
- **Rejected**: copying it into an image or a volume.

## 8. The guide is one document

- **Decision**: `docs/user-guide.md` holds everything. The README keeps a short start and links to it.
- **Not built**: publishing images, HTTPS, other people's access, running the browser tests in Docker.

## 9. Missing settings are explained in the chat

- **Decision**: a missing key or project does not stop `docker compose up`. The web chat and the CLI say what to do. So they do for a
  missing Google file with Docker Desktop. Docker without Docker Desktop stops with its own message, which the guide explains.
- **Why**: Docker Desktop ignores the setting that should stop it and creates an empty folder where the Google file is missing. That
  folder would also block a later login, so the message says to delete it.
- **Rejected**: required values in `compose.yml`, because `docker compose down` would then need them too.
