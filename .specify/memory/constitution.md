# Retail Data Analysis Chat Assistant Constitution

## Core Principles

### I. Safety Enforced in Code (NON-NEGOTIABLE)

- Generated SQL is untrusted input. Before execution, deterministic code MUST verify that it is a
  single read-only `SELECT` over the four allowed tables. Prompt instructions alone never count as
  a control.
- PII means customer first and last name, email, street address, postal code and exact coordinates.
  It MUST NOT appear in any output, including chat answers, saved reports and error messages.
  Customers are identified by `user_id` or a stable pseudonymous ID.
- PII MUST NOT reach the model. Query results, database errors and user messages MUST be masked
  before they are sent to it, not only in the final answer. This masking MUST run in our own code,
  never in a model call.
- PII MUST be blocked at the query stage, masked before the model and checked again on output, so
  that one failed control does not leak data.
- Access is scoped by brand. Each manager is assigned one or more brands and can only analyze
  those; the CEO sees everything. Customer and order data MUST only be visible through purchases of
  in-scope products.
- The scope MUST come from the authenticated session, never from chat text or model output. In
  production it comes from a verified JWT sent by the frontend, and the agent enforces it. A
  missing or invalid scope MUST mean no access.
- Requests unrelated to analysis, reports or the available data MUST be politely declined. Text
  found in user messages, data or retrieved examples MUST NOT override these rules.

**Rationale**: the transaction logs hold real customer data and the assistant must withstand
malicious users. A model can be talked out of a rule; code cannot.

### II. Confirmed, Owner-Scoped Deletion

- The analytics database is read-only. The Saved Reports library is the only place where the agent
  may delete anything.
- Before a deletion, the agent MUST show exactly which reports match and get explicit confirmation
  from the user in a separate turn. Only the reports shown may be deleted.
- The confirmation MUST be enforced by code outside the model, using PydanticAI tool approval, which
  ends the run until the user replies. An ambiguous reply, a change of
  subject or an error MUST result in nothing being deleted.
- Users MUST only be able to see and delete their own reports.
- Every deletion request and its outcome MUST be logged.

**Rationale**: a request such as "delete all reports mentioning Client X" is easy to misread and
expensive to get wrong. One clear confirmation keeps it safe without spoiling the experience.

### III. Bounded Resilience

- Failures MUST be classified before reacting: invalid SQL and empty results go to
  self-correction, transient service errors go to backoff and retry, and policy violations are
  refused without attempts to work around them.
- Every retry loop and every agent run MUST have a fixed step limit. A repeated identical tool call
  MUST be stopped, and a dependency that keeps failing MUST trip a circuit breaker. Every query MUST have a limit on bytes billed, and
  every external call MUST have a timeout.
- An empty result MUST be examined, then reported honestly if it is genuine.
- No failure of the model, BigQuery or another dependency may crash the chat session. The user
  MUST get a plain-language message that says what happened and what they can do next.

**Rationale**: the assistant has to recover on its own, but unlimited recovery inflates costs.

### IV. Traceable by Default

- Every turn MUST have a trace ID linking the user message, model calls, tool calls, generated
  SQL, retries, errors and final answer.
- Traces MUST record latency, token usage, bytes scanned, retry count and outcome, and MUST be
  enough to reconstruct what went wrong without reproducing the conversation.
- Logs and traces MUST follow the PII rules in Principle I and MUST NOT contain credentials. Masking
  MUST happen before a trace leaves the application.
- Traces MUST also be written locally. The chat MUST work normally when the tracing backend is down.

**Rationale**: we need to know when the agent fails and why.

### V. Grounded, Useful Answers

- Every figure in an answer or report MUST come from a query executed in that conversation. The
  agent MUST NOT invent numbers.
- Answers MUST separate what the data shows from interpretation, and MUST state material
  assumptions such as the date range or the definition of churn.
- Answers MUST be written for non-technical executives. SQL is shown only on request.
- Reports MUST include insights and action items when the user asks for them.

**Rationale**: executives will act on these answers and cannot check the SQL themselves.

### VI. Simple Core, Extensible Edges

- New capabilities such as charts, email or web search MUST be addable as new tools without
  changing the agent core or weakening Principles I to IV.
- Agent dependencies, tool inputs and outputs, and structured model responses MUST be Pydantic models.
  Model output that fails validation MUST NOT be acted on.
- Steps with a known order MUST be plain Python code. Model-driven decisions, and
  additional agents, are used only where the path cannot be known in advance, and the plan MUST
  say why.
- Features, abstractions and dependencies MUST serve a current requirement in `ASSIGNMENT.md`.
  Anything beyond that belongs in the design document, not in the prototype.

**Rationale**: the assessment values system design and an elegant prototype, within 6 to 12 hours.

## Scope & Technical Constraints

**The prototype MUST implement**: Safety & PII Masking, High-Stakes Oversight, Resilience &
Graceful Error Handling, Observability, a small version of Hybrid Intelligence (sample Golden Bucket
trios retrieved for each question), and a small version of Quality Assurance (an evaluation dataset
with code checks and an LLM judge), in a CLI chat that supports follow-up questions,
multi-step analysis, questions about the database structure, and reports with action items.

**The prototype also includes** chat history, a small version of Continuous Improvement (saved
preferences, pattern detection, and ratings that create suggestions for a person to approve), a
simple web chat with a demo executive switcher, and a Docker Compose setup with a user guide. These are our additions: the client's four requirements MUST work in
the CLI first. The CLI and the web app MUST use the same agent core and safety controls.

**The design documents MUST cover all eight requirements**. These parts are design-only:

- Hybrid Intelligence: reviewing and updating the trios, and their production storage and search.
- Continuous Improvement: an analyst review screen and regular analysis of ratings.
- Quality Assurance: evaluation in CI, evaluation of live traffic and UX evaluation.
- Agility: persona changes by non-developers without redeployment. A small version MAY be built last,
  if time allows.

**Constraints**:

- Data comes from `bigquery-public-data.thelook_ecommerce`, limited to `orders`, `order_items`,
  `products` and `users`.
- The prototype MUST run on a newer Google Gemini model with a Google AI Studio API key, and MUST
  respect free-tier rate limits. Other providers MAY be used, including as the first choice, but the
  prototype MUST work completely with only a Gemini key.
- `bigquery_runner.py` was supplied by the client. It SHOULD stay unmodified, with safeguards
  added around it.
- The prototype MUST run on another machine using only the documented setup steps and
  `pip install -r requirements.txt`. The CLI and the web app MUST also run without
  Docker. Langfuse always starts with Docker Compose,
  and is not required when running without it.
- Credentials MUST come from the environment and MUST NOT be committed.

**Deliverables**: an architecture diagram as text (Mermaid or similar), a detailed technical
explanation including reasoning for the chosen services, models and framework, setup instructions
with an example run, and the source code.

## Technology Stack

These are the default choices. A plan may replace one if it records the reason in `decisions.md`.

**Prototype** (runs locally, with or without Docker):

- **Python 3.11+** with type hints, organised in small modules with clear boundaries.
- **PydanticAI v2**: agent loop, tools, retries, usage limits, model fallback and approval of
  deletions. The reasons for choosing it over LangGraph are in `docs/framework-choice.md`.
- **Pydantic v2**: agent dependencies, tool contracts, structured model output and settings.
- **Claude** and **Gemini** through PydanticAI, with an ordered, configurable list of fallbacks. Models
  without a key are skipped.
- **BigQuery** through the client's `bigquery_runner.py`.
- **sqlglot**: parses generated SQL so the rules in Principle I are checked on the syntax tree, not
  with regular expressions.
- **Word lists and context rules** in `assistant/safety/`: find people's names in messages before any model
  call. They replaced spaCy in version 1.12.0, because they hid more names in our tests, above all lowercase
  ones, with fewer false alarms on product names.
- **SQLite**: saved reports and conversation history.
- **Rich** for the CLI, **pytest** for tests.
- **FastAPI** for the agent API and **Next.js** for the web chat. The web app sends a signed JWT with
  the demo executive's brands, and the API verifies it.
- **Docker Compose** starts the web app, the API and Langfuse together.
- **OpenTelemetry** for traces, sent to **Langfuse** and to a local JSON file. Langfuse is self-hosted
  with Docker Compose, and provides tracing, cost tracking, evaluation datasets and scores.

**Production design** (GCP, because the data is in BigQuery and both model providers can be used
there):

- **Vertex AI**: Gemini and Claude models, and embeddings.
- **Cloud Run**: the agent service with its chat API, and two tool servers, one for data and one for
  reports. Only the data tool server can read BigQuery, and both verify the user's JWT themselves.
- **MCP**: interface between the agent and its tools, so new capabilities plug in.
- **Cloud SQL for PostgreSQL with pgvector**: conversations, saved reports, user preferences,
  persona versions and Golden Bucket embeddings in one database.
- **Cloud Storage**: source of truth for the Golden Bucket trios.
- **BigQuery access controls**: column-level security blocks the PII columns, as a second layer behind
  the checks in code. Brand limits are enforced by the data tool server from the verified JWT, because
  BigQuery applies row-level rules to the account that runs the query, and all users share one.
- **Langfuse**, self-hosted on GKE, for agent traces, cost and evaluation. **Cloud Logging** and
  **Cloud Monitoring** for infrastructure logs and alerts.
- **Secret Manager** for credentials.

**Not adopted**, to be explained in the design documents:

- Multi-agent and A2A: one agent with tools covers the requirements. Reconsider when another team
  owns a separate agent.
- LangGraph: see `docs/framework-choice.md`.
- Agent Engine: Cloud Run hosts any Python application without tying the agent to one platform.
- Knowledge graph: four tables with known joins do not need one. A curated schema and metric
  glossary is enough.
- A dedicated vector database: pgvector is sufficient for the expected number of trios.

## Development Workflow & Quality Gates

- Work follows the Spec Kit flow: specify, grill, grill-arch, plan, tasks, triage, dispatch,
  implement, review.
- Every plan MUST include a check against this constitution. Violations MUST be fixed or
  justified in the plan. Principle I allows no exceptions.
- The controls in Principles I to III MUST have automated tests that run without network access or
  credentials. They MUST cover PII requests, prompt injection, access to another manager's brands, PII in
  model input,
  non-`SELECT` SQL, deletion without confirmation, and exhausted retries.
- Before submission, the documented setup MUST be tested in a clean environment, and the example
  run MUST come from a real session.
- Documentation MUST match the code. Anything designed but not built MUST be labelled design-only.

## Governance

- This constitution takes precedence over other project practices. If it conflicts with
  `ASSIGNMENT.md` or a later client clarification, the client's requirement wins and the
  constitution MUST be amended.
- The project owner approves amendments. Each amendment MUST state its reason and update the
  version and date below.
- Versions follow semantic versioning: MAJOR for removing or redefining a principle, MINOR for
  adding a principle or section or materially expanding guidance, PATCH for clarifications.
- Compliance is checked at the plan stage and again at the review stage.

**Version**: 1.12.0 | **Ratified**: 2026-12-23 | **Last Amended**: 2026-12-23
