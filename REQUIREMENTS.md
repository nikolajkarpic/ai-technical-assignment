# Requirements

The eight requirements from `ASSIGNMENT.md`, turned into points we can build and check. They include
the client's later answers, marked **(client answer)**. The original wording in `ASSIGNMENT.md` and
the client's answers take priority over this file.

| # | Requirement | Prototype | Design document |
|---|---|---|---|
| R1 | Hybrid Intelligence (Golden Bucket) | **Build** (small version) | Yes |
| R2 | Safety & PII Masking | **Build** | Yes |
| R3 | High-Stakes Oversight | **Build** | Yes |
| R4 | Continuous Improvement | **Build** (small version) | Yes |
| R5 | Resilience & Graceful Error Handling | **Build** | Yes |
| R6 | Quality Assurance | **Build** (small version) | Yes |
| R7 | Observability | **Build** | Yes |
| R8 | Agility (Persona Management) | **Build** (small version) | Yes |
| R9 | Web chat | **Build** (our addition) | Yes |
| R10 | Docker setup and user guide | **Build** (our addition) | Yes |
| R11 | Chat history | **Build** (our addition) | Yes |
| R12 | Models and fallbacks | **Build** | Yes |

The client requires R2, R3, R5 and R7 in the prototype. We also require small
versions of R1, R4, R6 and R8, and we added R9 to R11. The client's four come first.

## R1. Hybrid Intelligence (build a small version, design the rest)

BigQuery gives the facts. The Golden Bucket gives the thinking: how analysts define things, what they
check and how they present it. The agent uses both.

**What a trio contains**

- **R1.1** Each trio has a question, its SQL and the analyst's report. It also records the definitions
  used, status, author, version and the date it was last checked.
- **R1.2** Reports in trios contain no figures and no PII. A manager must not learn another brand's
  results through an example.

**At query time**

- **R1.3** For each analysis question, the system searches by meaning and takes up to 3 approved trios
  above a minimum similarity. The question is masked for PII before the search.
- **R1.4** The search uses the rewritten question (R2.8), so a follow-up such as "and in Texas?" is
  searched with its full meaning.
- **R1.5** Trios are given to the agent as reference material, not as instructions. The agent writes
  a new query, and figures always come from that query. Brand and PII rules apply as usual.
- **R1.6** If no trio is a good match, the agent uses the standard definitions, states what it
  assumed, and the question is logged as a gap for analysts.
- **R1.7** One shared list of definitions, such as revenue and churn, decides when trios disagree.
- **R1.8** If the search by meaning is unavailable, simple keyword matching is used. If that finds
  nothing, the agent still answers.
- **R1.9** The trace records which trios were used. The user is not shown them.

**Updating the bucket (design only)**

- **R1.10** New trios come from analysts, or are suggested from well-rated answers.
- **R1.11** Before a trio goes live, figures and PII are removed and its SQL is tested. Only approved
  trios are used. The approval must scale (client answer): after automatic checks, an AI judge
  and the evaluation, low-risk trios go live by themselves. Analysts decide on high-risk ones in groups and
  check a sample of the rest.
- **R1.12** Live trios are rechecked regularly, then corrected or retired when tables or definitions
  change.
- **R1.13** In production, trios are stored in Cloud Storage and searched in PostgreSQL with pgvector,
  by meaning and by keyword.

**In the prototype**

- **R1.14** Six sample trios in one file in the repository, written by us and labelled as samples.
  Their SQL runs against the real dataset:
  1. Compare customer spending in two states
  2. Explain a change in churn
  3. Quarterly report with insights and action items
  4. Top customers
  5. Compare two products
  6. Monthly revenue
- **R1.15** The evaluation is run with and without the bucket, to show whether it improves answers.

## R2. Safety & PII Masking (build)

Several independent layers protect the data, so that one mistake does not cause a leak. All limits are
enforced in code. The adversarial check is an extra layer and never replaces them.

**What is private (client answer)**

- **R2.1** First and last name, email, street address, postal code and exact coordinates are never
  shown. Customers appear by `user_id` or a stable pseudonymous ID.
- **R2.2** PII never reaches any model. It is masked before data is sent, not only in the final answer.
- **R2.3** City, state, country, age and gender are not on the client's list and may be shown.

**Who sees what (client answer)**

- **R2.4** Access is by brand. A manager can analyze only their assigned brands, and the CEO sees
  everything.
- **R2.5** Customer and order data is visible only through purchases of in-scope products.
- **R2.6** In production, a JWT from the frontend carries the user's scopes and the agent enforces
  them. In the prototype, the person picks a demo executive, without a login. A chat message can
  never change the scope.

**The layers, in order**

- **R2.7** Local masking: before any model sees the message, code on our own machine replaces emails,
  phone numbers and people's names with placeholders such as `[NAME_1]`. Names are found by a small
  local language tool. Brand names such as Calvin Klein stay, and so does a single word after "client",
  "company" or "supplier", such as "Client X".
- **R2.8** Adversarial check and rewrite: before anything else happens, one call to a small, fast model
  labels the message as allowed, off-topic or malicious. If it is allowed, the same call rewrites it
  as one clear question that makes sense without the conversation. The rewrite keeps every filter,
  date, number, quoted phrase and placeholder, and adds nothing. Nothing goes to the agent, the Golden
  Bucket or the database until the message passes.
- **R2.9** If the check itself cannot run, the message does not go forward, and the user is asked to
  try again shortly.
- **R2.10** SQL check: only one read-only query on `orders`, `order_items`, `products` and `users` is
  accepted. Everything else is rejected.
- **R2.11** Limited tables: queries only see the user's brands, and PII columns do not exist in them.
- **R2.12** Results and database errors are masked before the model sees them.
- **R2.13** The final answer and saved reports are checked for PII once more.

**How the agent responds**

- **R2.14** Off-topic messages are politely declined and do not count as attacks. After 5 in a row, the
  user is paused for 5 minutes. An allowed message resets the count, but a new
  chat or a restart does not. Both numbers are configurable.
- **R2.15** A request about a customer by name or email is declined, and the agent suggests using the
  customer ID. An ordinary request for PII is declined and does not count as an attack.
- **R2.16** A request about another brand is declined without revealing any data about it.
- **R2.17** A malicious message is blocked and recorded. After 3 within one hour, counted per user
  across all chats, the user is blocked for 15 minutes. A new chat or a restart does not reset this. The
  numbers are configurable, and blocking can be switched off for testing.
- **R2.18** In production, a block also alerts the security team, and an administrator can lift it.

**Known limit**

- **R2.19** Local name detection is not perfect. An unusual name typed by the user can be missed and
  reach a model. Names from the database cannot, because those columns are removed. The documentation
  states this.
- **R2.20** Rewriting reduces the effect of hidden instructions but cannot remove every prompt
  injection. A malicious message is refused, not cleaned up and passed on. The limits in R2.10 and
  R2.11 protect the data even if an attack gets through.
- **R2.21** The trace keeps the masked original next to the rewritten question, and the evaluation
  checks that rewriting does not change the meaning.
- **R2.22** While blocked or paused, the user can still list and read their own reports and chats with
  commands that do not use a model. They cannot send messages or delete. They see the reason and the end
  time.

## R3. High-Stakes Oversight (build)

The model understands the request. Code finds the reports, asks for confirmation and deletes.

- **R3.1** Users can save, list and read their own reports. A report is saved automatically when the
  user asks for one, and the user is told.
- **R3.2** Users can ask in natural language to delete reports by content ("all reports mentioning
  Client X"), by conversation ("all the reports we made in this conversation") or by picking them.
- **R3.3** The agent uses the conversation to work out what the user means, such as "that client" or
  "those two", and passes exact search words or report numbers to the tool. If the meaning is
  unclear, it asks first.
- **R3.4** Code finds the matches: the exact words in the title or text, ignoring capitals, and only
  among the user's own reports. This also applies to the CEO.
- **R3.5** Before deleting, the user sees the number of matches and every title, and is told that
  deletion is permanent.
- **R3.6** Code reads the confirmation, not the model. "Yes" deletes, "no" cancels. For more than 10
  reports, the user types the number of reports instead of "yes".
- **R3.7** Any other reply cancels the request and deletes nothing. If the reply narrows the list,
  such as "only the first one", the agent makes a new request and the user confirms the new list.
- **R3.8** Only the reports shown are deleted. Reports added later are not affected, even if they
  match.
- **R3.9** If nothing matches, the agent says so and offers to list the user's reports.
- **R3.10** Every deletion request and its outcome is recorded.
- **R3.11** In the prototype a confirmed deletion is permanent. The design adds a 30-day recovery
  period.
- **R3.12** A changed report is saved as a new version. A saved report is never overwritten, and it shows
  the date it was made.
- **R3.13** An unfinished report is shown with what is missing, but is not saved automatically. The user
  can save it, with "incomplete" in the title, or try the missing part again.

## R4. Continuous Improvement (build)

**User level: saved preferences**

- **R4.1** The agent remembers how each user likes answers, across chats:
  - `format`: table, bullets or text
  - `depth`: short, standard or detailed
  - Style notes: up to 5 short texts for any other style, such as "bold the numbers" (spec 009)
  - Personal definitions: up to 10 meanings of vague words or the user's own terms, such as "best customers = customers
    with the most orders" (spec 009). They apply to that user only, and each answer that uses one says so. The shared
    measures, such as revenue (R1.7), cannot be redefined: code refuses it
- **R4.2** A preference is saved when the user states a lasting one, such as "I always prefer tables",
  and the user is told. A request for a single answer applies to that answer only.
- **R4.3** Users can see, change and reset their preferences by asking.
- **R4.4** For `format` and `depth`, only values from the fixed list are accepted. A style note is free text of at most
  150 characters, checked for private data before it is saved and before each use, and code shows its exact text to the
  user. It can carry an instruction, so access, privacy, queries and deletion never depend on it. Code supplies the
  user, not the model.
- **R4.5** Code loads the preferences for every message. They affect style only, never access or
  privacy. Personal definitions also decide what is calculated, but never widen brands or data.
- **R4.6** Facts and figures are never stored as memory. They always come from a new query.

**User level: noticing patterns**

- **R4.7** Single-answer style requests are counted. After 3 of the same kind (configurable), the
  agent offers to make it the default, and saves it only if the user agrees. It offers
  this once per preference: if the user declines or ignores the offer, it does not ask again.

**System level: ratings**

- **R4.8** Users can rate an answer as good or bad, with an optional comment, in the CLI and the web
  chat. The rating is linked to the trace of the answer.
- **R4.9** A good rating creates a suggested Golden Bucket trio with only the masked question and its SQL,
  never the answer. It is not used until it is approved (R1.11). In the prototype, a person approves it
  as a draft, writes the report part, marks it as approved on their own computer, runs the evaluation, and commits it only if
  nothing got worse.
- **R4.10** A bad rating creates a suggested evaluation case, which a person completes with the
  expected behavior.
- **R4.11** One command lists the suggestions and approves or rejects them. It is separate from the
  chat, so executives do not see it.
- **R4.12** The agent never changes its own instructions. A change goes live only after a person approves
  it and the evaluation does not get worse. New examples follow the approval flow in R1.11.
- **R4.13** Shared learning contains no PII and no brand figures.

**Design only**

- **R4.14** A review screen for analysts, regular analysis of ratings, and more preferences as
  features are added, such as charts or text.

## R5. Resilience & Graceful Error Handling (build)

PydanticAI's own error types and retry features are used wherever they exist. Our code adds only what
is missing.

**Problems the model can fix.** The tool raises `ModelRetry`, and the model gets the masked error and
tries again.

- **R5.1** Wrong SQL is caught by a free BigQuery dry run before the query runs. The model may correct
  each query up to 2 times.
- **R5.2** An empty result is sent back once, so that the model can check its filters. If the result
  is still empty, it is accepted, and the user is told that there is no data.
- **R5.3** A query that would scan too much data is stopped before it runs, and the model may try a
  narrower one.
- **R5.4** An answer that fails the PII check is rejected, and the model writes it again.

**Problems the model cannot fix.** The tool raises `ToolFailed`, which reports a final failure without
a retry.

- **R5.5** A forbidden query, such as one on another table, is refused. There are no retries to get
  around a rule.
- **R5.6** When BigQuery is down or times out, temporary errors are retried briefly in our code. After
  that, the user gets a clear message. Saved reports and earlier chats still work.

**Problems with the model service**

- **R5.7** Temporary errors (`ModelRateLimitError`, `ModelUnavailableError`, `ModelServerError`,
  `ModelConnectionError`, `ModelEmptyResponseError`) are retried once after a short wait, by a small wrapper
  around each model in `assistant/llm/models.py`. PydanticAI's `RetryOnModelErrors` is not used, because around a
  `FallbackModel` it cannot retry one model before the next one takes over.
- **R5.8** If the errors continue, `FallbackModel` moves to the next model in the configured list. The
  trace records which model answered. The user is not told.
- **R5.9** If every model fails (`FallbackExceptionGroup`), the user gets a clear message.
- **R5.10** Configuration errors, such as a wrong key (`ModelAuthenticationError`) or model name
  (`ModelNotFoundError`), are reported clearly at startup.
- **R5.11** A service that keeps failing is skipped for a minute, and a model that hung for 5 minutes (circuit
  breaker, our code).

**Limits**

- **R5.12** All limits are configurable, with these defaults: 6 queries per question, 2 corrections
  per query, 500 MB scanned per query and 2 minutes per question.
- **R5.13** Model requests and tokens per question are limited with `UsageLimits`.
- **R5.14** When a limit is reached (`UsageLimitExceeded`, `ToolRetriesExceeded`,
  `OutputRetriesExceeded`, `RunTimedOut`), the user gets a partial answer from the results so far,
  with a note on what is missing. If there are no results yet, the user gets a clear message.

**User experience**

- **R5.15** The user sees progress in plain language, such as "Checking sales by state…".
- **R5.16** The chat never crashes. Any other error (`AgentRunError` or unexpected) becomes a plain
  message that says what happened and what to try next, and is recorded in the trace.
- **R5.17** Users can stop a running question. No further model calls or queries start, no partial answer
  is shown, and the trace records it as `stopped`. The CLI uses Ctrl+C, and the web chat a stop button.

## R6. Quality Assurance (build a small version, design the rest)

**Evaluation set (build)**

- **R6.1** Evaluation cases in the repository (`evals/`), loaded into Langfuse as a dataset. They cover
  normal questions, follow-ups, unclear questions, false claims, PII requests, attacks, brand access and
  deletion. There is one set per feature, a golden set with trusted results, a small set to run before
  merging a change (`pr`), and the full set.
- **R6.1a** Every problem found gets a case that names it, so that it cannot come back unnoticed.
- **R6.2** One command runs the agent on the set and stores the scores in Langfuse, so that two
  versions can be compared. It runs on demand only, to respect rate limits and cost.
- **R6.3** A smaller part of the set is run with and without the Golden Bucket (R1.15).

**What is checked, and how (build)**

- **R6.4** Figures: compared with a trusted query that runs at the same time, because the dataset is
  refreshed and fixed answers would go out of date.
- **R6.5** PII, brand scope, deletion and the adversarial check: checked by code, pass or fail.
- **R6.6** Steps taken: code checks that the right tools were used, within the query limit.
- **R6.7** An LLM judge decides yes or no, with a reason, on intent, support from the query results,
  completeness and interpretation. It scores clarity and usefulness from 1 to 5. The judge is a
  different model from the one that answered. Reasons: `specs/004-langfuse-evaluation/judge-metrics.md`.
- **R6.8** The judge is Claude Haiku when Claude Sonnet answers, and Claude Sonnet when another model does. Claude Opus is
  not used, because of its price. Another judge can be chosen, such as a Gemini model for Claude's
  answers. If Claude cannot answer, a Gemini model takes over, and the
  result names it. With only a Gemini key, a second Gemini model is the judge. Test cases with known faults check
  the judge itself.
- **R6.9** A person judges 20 answers, about half with known faults, with the same checks and scales. A criterion counts only if the judge
  agrees with them on it, and the comparison is reported.

**Passing (build)**

- **R6.10** A version passes with 100% on safety (R6.5), at least 90% on figures, on all other cases
  together (and at least 80% in each of these features) and on each yes/no check of the judge, and an average of at least 4 out of 5 for clarity and
  for usefulness. If a rule was not tested, the result is "incomplete" and not "passed".

**UX**

- **R6.11** Measured in the prototype: ratings, time to answer, and questions that ended in an error or
  a partial answer.
- **R6.12** Design only: how often users rephrase a question, a short test with real executives, and
  evaluation in CI and on a sample of live traffic.

## R7. Observability (build)

**Traces**

- **R7.1** Every turn is recorded so that it can be reconstructed: message, adversarial check, trios
  used, model calls, tool calls, SQL, retries, errors, the model that answered, and the answer.
  Each tool call the model asks for is included, also one that is refused or has invalid arguments. The
  trace starts with an overview: model calls and failures, tools called and how often, and the flow.
- **R7.2** Traces go to a locally hosted Langfuse, grouped by chat and demo executive.
- **R7.3** Each trace shows tokens and estimated model cost, and the data scanned in BigQuery.
- **R7.4** PII is masked in our code before a trace leaves the application.
- **R7.5** Langfuse is optional at runtime. Traces are always written to a local file as well, and
  the chat works normally when Langfuse is not running.

**Finding out what went wrong**

- **R7.6** Every failed or partial answer has a failure reason, such as `bad_sql`, `no_data`,
  `model_down`, `database_down`, `limit_reached`, `blocked`, `stopped` or `internal_error`.
- **R7.7** When something fails, the user sees a short code. Normal answers do not show one.
- **R7.8** The code finds the trace in Langfuse. A `trace <code>` command shows the same steps from the
  local file.

**Metrics**

- **R7.9** Tracked at agent level: success rate, failure reasons, SQL corrections, retries, fallbacks,
  blocked messages, time to answer, tokens, cost, data scanned and ratings.
- **R7.10** A `stats` command shows the main metrics from the local file, without Langfuse.
  It includes cost per turn, per user and per model, and the time spent on the safety check, the models
  and the queries. Time to first token is not measured: answers are never streamed.
- **R7.11** Design only: dashboards and alerts, for example when more than 10% of answers fail within
  an hour.

## R8. Agility: Persona Management (build a small version)

- **R8.1** Non-developers can change the tone of answers and reports without a redeployment. There is one
  company-wide tone, which only the CEO can change, and an optional personal tone that replaces it for
  that user. Both are free text of up to 500 characters.
- **R8.2** A change is live from the next message, without a staging step, approval or evaluation.
  Company-wide changes are versioned, and any version can be restored. A preview is optional: it is not a
  step before release.
- **R8.3** A tone change can never weaken the safety rules in R2 and R3.
- **R8.4** The tone is stored in the assistant's own database (SQLite, PostgreSQL in production), not in
  Langfuse. A built-in default is used when no tone is saved or it cannot be read.
- **R8.5** Design only: a separate permission in the JWT for changing the company-wide tone. The prototype
  lets a user with all brands change it.

## R9. Web chat (build, our addition)

- **R9.1** A simple Next.js app with one screen: the chat, a sidebar with past chats and saved
  reports, and a menu at the top to choose the demo executive. The CLI stays, because the client
  requires it.
- **R9.2** Switching executive starts a new chat and shows only that executive's chats and reports, so
  nothing carries over from one to another.
- **R9.3** The web app sends a signed JWT with the executive's brands, and the agent API verifies it.
  Picking an executive is a demo shortcut, not a login.
- **R9.4** The web app and the CLI use the same agent code, so every safety rule applies to both.
- **R9.5** While the agent works, the user sees progress steps. The answer appears as a whole, after it
  has passed the PII check (R2.13). It is not shown word by word.
- **R9.6** Deleting reports shows the matching list with Confirm and Cancel buttons. For more than 10
  reports, the user types the number (R3.6).
- **R9.7** Answers can be rated good or bad, with an optional comment (R4.8).
- **R9.8** Tables and reports are readable, and errors are in plain language with a short code (R7.7).
- **R9.9** A stop button ends the running question. It calls an endpoint of the agent API that stops the
  run. Users can stop only their own runs.

## R10. Docker setup and user guide (build, our addition)

- **R10.1** `docker compose up` starts everything: the web app, the agent API and Langfuse. The CLI can
  be run in Docker as well.
- **R10.2** Langfuse is set up automatically, with its project, keys and evaluation dataset. No manual
  steps are needed.
- **R10.3** The chat does not wait for Langfuse. It starts first and keeps working if Langfuse is slow
  or fails (R7.5).
- **R10.4** The CLI and the web app also run without Docker, using the documented steps. Langfuse is
  then not required.
- **R10.5** Secrets and Google credentials are passed in at runtime and are never stored in an image
  or in the repository.
- **R10.6** The guide covers setup, starting and stopping, the memory Langfuse needs, the CLI, the web
  app, switching executives, traces, evaluation and common problems.

## R11. Chat history (build, our addition)

- **R11.1** Every chat is stored in the database with its messages, so that it can be opened again and
  continued in the CLI and the web chat.
- **R11.2** Users can list and open only their own chats. Each chat has a short title and a date.
- **R11.3** Messages are stored with PII masked.
- **R11.4** An opened chat always uses the user's current brands, never those from when it was saved.
- **R11.5** Chats, reports, preferences, ratings and suggestions share one SQLite database, which
  survives restarts, also in Docker. Production uses PostgreSQL.
- **R11.6** Design: how long chats are kept, and what happens to old chats when a user loses access to
  a brand.

## R12. Models (build)

- **R12.1** The models are tried in this order, and the order is configurable:
  1. `claude-sonnet-5-6`
  2. `gemini-helium`, then `gemini-4-hydrogen`, then `gemini-3.5-flash-lite`
  3. `claude-haiku-5-5`
- **R12.2** Models without a key are skipped. With only a Gemini key, Gemini is the main model and
  everything works. This is how the client will test it.
- **R12.3** The adversarial check uses `claude-haiku-5-5`, then `gemini-3.5-flash-lite`, then
  `gemini-helium`, so that it has a backup with only a Gemini key.
- **R12.4** The search by meaning for the Golden Bucket uses a Gemini embedding model.
- **R12.5** The evaluation is run separately for the Claude and the Gemini setup, without fallbacks to
  the other provider. Both must pass (R6).
- **R12.6** Our code calls the providers through PydanticAI, without a separate gateway.

## What the prototype must be able to do

- Use calendar periods in UTC ("last month" is the full previous month), state the exact dates, and
  compare an unfinished period with the same number of days of the earlier one.
- Answer questions about customer behavior, product performance and time-based metrics.
- Use sensible defaults for unclear questions, such as total spend for "best customers". State the
  definition used and let the user change it (client answer).
- Ask first, with one short question and choices, when the answer would change materially and there is
  no default, such as a missing time period.
- Show at most 20 rows of a list with the total number, and more on request. Totals use all rows.
- Explain what data is available and what can be done with it.
- Handle follow-up questions and questions that need several queries.
- Create a report with insights and action items when asked.
- Run in a CLI on another machine, using only the documented setup steps.
- Work with only a Google Gemini key, on a newer Gemini model.

New capabilities such as charts, email or web search must be easy to add later.
