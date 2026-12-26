# Implementation Plan: Docker Setup and User Guide

**Branch**: `006-docker-user-guide` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

**Input**: `specs/006-docker-user-guide/spec.md`, constraints from [decisions.md](decisions.md)

## Summary

A `compose.yml` in the root starts the web chat, the API and the existing Langfuse setup. A short-lived setup service creates all
secrets on the first start. The assistant itself changes in one place: the address that the API listens on. One guide covers setup and use.

## Technical Context

**Language/Version**: Python 3.11+, TypeScript with Next.js, Docker Compose

**Primary Dependencies**: no new packages. Base images: official Python and Node.js, with fixed versions

**Storage**: the existing SQLite file, in a Docker volume

**Testing**: pytest offline for the setup script, `docker compose config` in CI, and the checks in [quickstart.md](quickstart.md) by hand

**Constraints**: works with only a Gemini key, and without Docker or Langfuse. No secret in an image

**Scale/Scope**: one person on one computer

## Constitution Check

| Principle | Result | How |
|---|---|---|
| I. Safety enforced in code | Pass | Same code in Docker. Ports only on 127.0.0.1. The web app gets no model key or Google file |
| II. Confirmed, owner-scoped deletion | Not affected | |
| III. Bounded resilience | Pass | Copying the evaluation cases has a limited number of attempts |
| IV. Traceable by default | Pass | The local trace file is in a volume. The chat does not wait for Langfuse |
| V. Grounded, useful answers | Not affected | |
| VI. Simple core, extensible edges | Pass | No change to the agent |
| Credentials not committed | **Exception** | The demo login of Langfuse, accepted by the project owner (decision 4) |

Checked again after the design: no other violations.

## Project Structure

```text
compose.yml                     api, chat, cli and cases; includes Langfuse (new)
Dockerfile                      API, CLI, setup and cases (new)
web/Dockerfile                  web app, built from the root (new)
.dockerignore                   keeps .env, data and logs out of the images (new)
deploy/langfuse/compose.yml     setup service; services read the created secrets; demo login
deploy/langfuse/setup.py        creates missing secrets (new)
assistant/api.py                address from the environment, 127.0.0.1 by default
assistant/langfuse_setup.py     takes the secrets from the setup service
evals/__main__.py               command that only copies the cases to Langfuse
.env.example                    optional settings
.github/workflows/ci.yml        checks the Compose file and builds both images
docs/user-guide.md              the guide (new)
README.md                       short start, link to the guide
tests/                          setup script, API address, Langfuse command
```

The web app reads `executives.toml` one folder above `web/`, so its image is built from the root of the repository.

## Documents to change with the code

| File | Change |
|---|---|
| `docs/architecture.md` | Docker Compose is built, no longer "planned" |
| `docs/build-plan.md` | Status of 006 |
| `CLAUDE.md` | Only if a command changes |
