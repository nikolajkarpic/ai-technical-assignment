# Retail Data Analysis Chat Assistant

Chat agent with a CLI and a simple web app that lets non-technical retail executives analyse
`bigquery-public-data.thelook_ecommerce`, plus a production HLD.

- Requirements: `REQUIREMENTS.md` (checkable list), `ASSIGNMENT.md` (original client text)
- Architecture, model calls, tools and diagrams: `docs/architecture.md` (draft)
- Prompts and what each model call receives: `docs/prompts.md`
- Build order, specs and what runs in parallel: `docs/build-plan.md` (keep its status column current)
- Web chat: `web/` (Next.js) and `assistant/api.py`, decisions in `specs/005-agent-api-web-chat/decisions.md`.
  Browser tests: `npm run test:e2e` in `web/`, with scripted models from `tests/fake_api.py`
- Evaluation sets: `evals/README.md`. Every problem found gets a case there that names the issue
- Rules (read before planning or coding, they win over this file): `.specify/memory/constitution.md`

## Stack

- Prototype: Python 3.11+, PydanticAI v2, Pydantic v2, sqlglot, SQLite, Rich, pytest
- Web: Next.js chat app, talking to the agent through a small FastAPI service
- Running it: `docker compose up` starts the web app, API and Langfuse; the CLI and web app also run
  without Docker and without Langfuse
- Observability and evaluation: Langfuse, self-hosted locally with Docker Compose, fed by OpenTelemetry
- Models, in order: Claude Sonnet, Gemini (three models), Claude Haiku. Models without a key are
  skipped, and everything must work with only a Gemini key, because the client tests that way.
  Details: R12 in `REQUIREMENTS.md`. Respect the Gemini free-tier rate limits.
- Data: BigQuery through `bigquery_runner.py`: client-supplied, wrap it rather than edit it
- Production design: GCP with Vertex AI, Cloud Run, MCP tools and Cloud SQL with pgvector
- Reasons and rejected options: Technology Stack section of the constitution, and
  `docs/framework-choice.md` for PydanticAI over LangGraph
- The PydanticAI v2 API differs from v1: check the current docs before using it

## Scope

- Build: safety and PII masking, confirmed deletion of saved reports, resilience, observability,
  a small Golden Bucket (six sample trios in a file, retrieved per question), and a small
  evaluation set with code checks and an LLM judge
- Also build: chat history, saved preferences (format, depth, style notes and personal definitions) with pattern detection, answer
  ratings that create suggestions for a person to approve, web chat with a demo executive switcher,
  Docker Compose setup, a user guide and tone changes (company-wide and personal)
- Order: follow `docs/build-plan.md`. The client's four requirements work in the CLI before anything else
  starts
- Design only: analyst review screen, production storage and search, a separate permission for changing
  the company-wide tone, evaluation in CI and on live traffic
- Label anything designed but not built as design-only

## Client answers

Access scope:

- Access is by brand, not category. Each manager has one or more brands and can only analyze those.
  The CEO sees everything, so managers do not see company-wide totals.
- Customer and order data is only visible through purchases of in-scope products. About 30% of
  orders mix brands, so filter by item and never expose `orders.num_of_item` to a manager.
- The manager-to-brand mapping is ours to design. The prototype uses a config file.

PII:

- Never show first or last name, email, street address, postal code or exact coordinates. Refer to
  customers by `user_id` or a stable pseudonymous ID.
- PII must never reach the LLM. Mask query results, database errors and user messages before they
  are sent to the model, and check the final answer as well.

Authentication:

- Production: the frontend sends a JWT with the user's scopes (such as brands). The agent verifies
  it and enforces access. The CLI is only for the prototype.
- Prototype: no login. The person picks a demo executive when starting the CLI or in the web app.
  State this limitation in the setup instructions.
- The web app sends a signed demo JWT and the API verifies it. Switching executive starts a new chat.

Golden Bucket and unclear questions:

- There are no real trios. We define the format and write a small sample set. Explaining in the design how the
  bucket is updated and how examples are provided at query time matters most.
- Approval of new trios must scale: human review alone does not.
- Unclear questions: use a sensible default ("best customers" means total spend), state it and let the user
  override it. Ask when something like the time period materially changes the answer.

Demo executives (made up, approach confirmed by the client), defined by brand in a config file:

- `ceo`: all brands
- `calvin_klein_manager`: Calvin Klein, Calvin Klein Jeans, Calvin Klein Performance
- `diesel_manager`: Diesel

## Assumptions

- The demo user is loaded into the same typed scope object that a verified JWT would produce, so the
  enforcement code is the same in both cases. A chat message can never change it.
- Products without a brand are visible to the CEO only.
- Hiding results for very small groups is design-only. The client allows showing customers by ID.
- A confirmed report deletion is permanent in the prototype. The design adds 30-day recovery.

## Coding rules

- Never stream an answer word by word: show progress steps, then the whole answer after the PII check.
- The CLI and the web app share one agent core. Neither contains safety logic of its own.
- Agent dependencies, tool inputs/outputs and structured model output are Pydantic models.
- Use plain Python for known steps; use the model only where the path is unknown.
- Enforce safety in code, never only in a prompt. Treat generated SQL as untrusted.
- Order for every message: mask PII locally, adversarial check and rewrite, Golden Bucket lookup, agent, answer check,
  trace. A message that fails the adversarial check goes no further. If the check cannot run, stop.
- User identity and product scope come from the session, never from chat text or model output.
- Deletion goes through PydanticAI tool approval and removes only the reports that were shown.
- Use PydanticAI's error types: `ModelRetry` for what the model can fix, `ToolFailed` for what it
  cannot (including broken rules), and `FallbackModel` for model errors, with our own retry wrapper in
  `assistant/llm/models.py` (not `RetryOnModelErrors`, see R5.7).
- Every loop has a limit; every external call has a timeout; every query has a bytes-billed cap.
- No PII or credentials in model input, output, logs, traces or fixtures.
- Langfuse is optional at runtime: always write traces to a local file too, and never let a tracing
  failure affect the chat. Mask PII before export.
- Use code for checks with an exact answer, and the LLM judge only for judgment.
- Tests for these controls run without network access or credentials.
- New capabilities are new tools; do not change the agent core for them.

## Workflow

Spec Kit: `/speckit-specify` → `/speckit-plan` → `/speckit-tasks` → `/speckit-implement`.
The grill, triage, dispatch and review hooks run automatically.
Pull requests follow `.github/pull_request_template.md` and are merged into `main` with a merge commit after CI passes.
