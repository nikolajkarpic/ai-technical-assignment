# Architecture decisions: CLI Assistant

The plan treats these as constraints. D1 to D5 were settled earlier in `docs/architecture.md` and the
constitution. The rest come from the architecture interview.

## D1. One agent, one check with rewrite, tools as Python functions

- **Decision**: one analyst agent. A separate model call checks and rewrites each message first. Tools run
  inside the agent process.
- **Why**: every question needs the same skills and tables. The check must decide before the agent sees
  anything.
- **Rejected alternatives**: several agents (more calls and failure points); MCP servers in the prototype
  (production design only).

## D2. Limited tables in front of BigQuery

- **Decision**: our code checks the SQL and replaces the four tables with limited versions for the user's
  brands. `bigquery_runner.py` stays unchanged, and limits are set on its client.
- **Why**: protected data is not there, even if the model is tricked. Tested on the real dataset.
- **Rejected alternatives**: rules in the prompt (can be talked around); editing the client's file.

## D3. Code reads the delete confirmation

- **Decision**: PydanticAI tool approval ends the run. Our code reads the reply and deletes only the
  reports shown.
- **Why**: a model must not be able to confirm its own deletion.
- **Rejected alternatives**: letting the model interpret the reply.

## D4. Local storage

- **Decision**: one SQLite file for chats, messages, reports, deletion requests and blocks.
- **Why**: no server to install, survives restarts.
- **Rejected alternatives**: PostgreSQL in the prototype.

## D5. Local trace file

- **Decision**: every turn is written to a local JSON file, masked first. Langfuse is added in spec 004.
- **Why**: tracing must work without any extra service.
- **Rejected alternatives**: Langfuse only.

## D6. One package, one folder per part, one entry point

- **Decision**: package `assistant/` with `config.py`, `models.py`, `data/`, `safety/`, `storage/`, `llm/`,
  `tracing/`, `agent.py`, `service.py` and `cli.py`. Prompts are text files in `prompts/`. `service.py` is
  the only entry point: send a message, confirm a deletion, stop a run.
- **Why**: the four parts of the build plan touch separate files and can be built in parallel. The CLI and
  the later API use the same functions, so neither can skip a safety step.
- **Rejected alternatives**: a few large files (hard to build in parallel).

## D7. Built-in sqlite3

- **Decision**: Python's `sqlite3`, with all SQL inside `assistant/storage/`.
- **Why**: about five small tables, nothing extra to install, easy to review. A later move to PostgreSQL
  changes only this folder.
- **Rejected alternatives**: SQLAlchemy (a library and extra code for a move this project does not make).

## D8. Structured answers, checked before anything is shown

- **Decision**: the agent returns a Pydantic model with a `kind`: `answer`, `report`, `question` or
  `declined`, plus the text, a title for reports, choices for questions and what is missing. PydanticAI
  validates the structure, and an output check looks for PII. If either fails, the model writes the answer
  again. Our code saves complete reports itself. The CLI, and later the web chat, show each kind
  differently.
- **No streaming**: answers appear only after both checks pass. The user sees progress steps meanwhile.
- **Why**: code can react to the kind of answer, the agent cannot forget to save a report, and nothing
  unchecked reaches the screen.
- **Rejected alternatives**: plain text with the model calling `save_report` for every report (it can
  forget, or claim it saved); word-by-word streaming (shows text before it is checked).

## D9. Output check looks only for what it can recognize reliably

- **Decision**: reject answers containing emails, phone numbers, coordinate pairs, street addresses, or a
  private value the user typed that was masked. Those typed values are kept in memory for the session
  only and never stored.
- **Why**: a last safety net behind the removed columns. Customer IDs and ordinary numbers must not cause
  false alarms.
- **Rejected alternatives**: name detection on every answer (rejects brand and product names); a second
  model call (cost, time, can be wrong). Postal codes look like ordinary figures, so they are protected
  by the removed column only.

## D10. Decided without a question

- **Async core**: `service.py` is async, so that one run can be stopped by Ctrl+C now and by an API
  endpoint later.
- **Tests**: offline by default, with fake models and a fake BigQuery. A few live checks run only on
  request.
- **Figures**: the prompt requires figures from query results. Checking them in code is part of the
  evaluation in spec 004, because calculated values such as percentages do not appear in the results.
