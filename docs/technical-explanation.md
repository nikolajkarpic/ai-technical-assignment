# Technical explanation

How the assistant works in production, why it is built this way, and how it meets each requirement. The diagrams are in
[architecture.md](architecture.md). Each part says what is **built** in the prototype and what is **design only**.

- [1. Why these services, models and framework](#1-why-these-services-models-and-framework)
- [2. How data flows](#2-how-data-flows)
- [3. Errors and fallbacks](#3-errors-and-fallbacks)
- [4. Setup and example run](#4-setup-and-example-run)
- [5. The eight requirements](#5-the-eight-requirements)
- [6. Cost and speed](#6-cost-and-speed)
- [7. What is not proven yet](#7-what-is-not-proven-yet)

**The main idea:** the model decides *what to look up* and *how to explain it*. Ordinary code decides *what may be seen, changed
and shown*. A model can be tricked or make mistakes, so no safety rule depends on it.

## 1. Why these services, models and framework

**Services.** The sales data is already in BigQuery, so everything runs in Google Cloud and the data does not leave it. The reason
for each service and the rejected alternative are in [architecture.md](architecture.md#why-these-services).

**Framework.** PydanticAI, because this is one agent with a few tools and strict rules, not a workflow with many branches. The
comparison with LangGraph is in [framework-choice.md](framework-choice.md).

**Models.** Each job has its own list of models. If one fails, the next takes over. Models without a key are skipped, so a
Gemini key alone is enough.

| Job | Models, in order | Why |
|---|---|---|
| Answer questions | Claude Sonnet, three Gemini models, Claude Haiku | Needs correct SQL and careful explanations |
| Safety check and rewrite | Claude Haiku, two Gemini models | Runs before every message, so it must be fast and cheap. It took 0.9 seconds on average and $0.0002 per call in the [example run](example-run.md) |
| Search for analyst examples | A Gemini embedding model | Finds examples by meaning. Without it, words are compared |
| Judge, in the evaluation only | Claude Haiku. Claude Sonnet if Haiku gave the answers | The judge must be another model than the one that answered |

- **Why not the cheapest model for answers?** We measured it. Claude Haiku cost $0.002 per message, but only 10 of its 14 checked
  answers were fully supported by the data. For example, it wrote that 2 customers had returns when it was 3. With Claude Sonnet it
  was 15 of 15. The two runs had different judges, so this is an indication and not an exact comparison.
- **Why Claude first, when Gemini was preferred?** Reliability in our tests. The two larger Gemini models did not respond in time on
  26 and 27 December, while Claude Sonnet completed its evaluation runs. We have not compared the quality of their answers. With only
  a Gemini key, Gemini is used for everything, and the order is a setting.
- **Why not Claude Opus?** Its price. Sonnet's answers were good enough in our evaluation.
- **Why Gemini second?** If one provider is down, the backup should come from another one. Haiku is last, for the case that all of
  Gemini fails too.
- **In production**, both come from Vertex AI: one contract, Google Cloud identities instead of API keys, and the same place
  as the data. A failure of Vertex AI itself would stop both, and the user then gets a clear message.

## 2. How data flows

The path of a message is drawn in [architecture.md](architecture.md#2-what-happens-to-a-message). This is what each part receives:

| From, to | What is sent | What is never sent |
|---|---|---|
| Browser to agent | The message, and a signed token with the user's brands | |
| Agent to the models | The masked message, table descriptions, masked query results, saved style | Names, emails, addresses, results of other brands |
| Agent to the data tool | SQL written by the model, and the user's token | |
| Data tool to BigQuery | The checked SQL on limited tables | SQL as the model wrote it |
| Agent to the database | Masked chats, reports, preferences, ratings | The original message |
| Agent to Langfuse | Masked traces | Personal data |

**What is stored, where and for how long** (production):

| Data | Where | Kept for |
|---|---|---|
| Sales data | BigQuery | Managed by the company, read only |
| Chats | Cloud SQL | 12 months after the last message |
| Saved reports | Cloud SQL | Until the user deletes them, then 30 days for recovery |
| Preferences, notes, personal definitions, tones | Cloud SQL | Until the user changes or removes them |
| Traces | Langfuse | 90 days |
| Golden Bucket trios | Cloud Storage, search index in Cloud SQL | All versions |

The periods are settings, and a nightly job deletes what is older. The prototype keeps everything until the user deletes it.

**When a manager loses a brand** (design only), old chats and reports may still hold its figures. Every chat and report is stored
with the brands that applied when it was made. If one of them is no longer in the user's token, the chat or report is hidden. It
comes back when the access returns. The prototype already stores the brands with each chat, and does not give the agent earlier
messages from a chat made with other brands.

## 3. Errors and fallbacks

Three rules: what the model can fix goes back to the model, what it cannot fix is not tried again and again, and the user always
gets a plain message. **All of this is built.**

| What goes wrong | What the assistant does | What the user sees |
|---|---|---|
| Wrong SQL | BigQuery checks the query for free before it runs. The model gets the masked error and corrects it, up to 2 times | Only the progress |
| Empty result | The model checks its filters once. If it is still empty, that is the answer | "No data", with the period and filters used |
| Query would read more than 500 MB | Stopped before it costs anything. The model tries a narrower one | Only the progress |
| Forbidden query, such as another table | Refused, without another try | The assistant says what it cannot show |
| Model busy or down | One quick retry, then the next model. A model has 20 seconds for each call. One that fails 3 times in a row is skipped for a minute, and one that hangs for 5 minutes | Nothing, or a slightly longer wait |
| All models down | The question ends | "The AI service is not available right now", with a code |
| BigQuery down | A short retry, then the question ends | "The sales data cannot be reached right now". Saved reports and earlier chats still open |
| Safety check cannot run | The message goes no further | A request to try again in a minute |
| Too many steps or too slow | The assistant answers with the results so far | The answer, and what is missing |
| Search for analyst examples fails or takes over 2 seconds | Search by words, then an answer without examples | Nothing |
| Langfuse down | Traces are still written to a local file | Nothing |
| Anything unexpected | Recorded with its type, without private text | A plain message with a code |

**Costs cannot run away.** Each question has at most 6 queries, 2 corrections for each query, 500 MB for each query, 1 million tokens and
2 minutes. All limits are settings.

## 4. Setup and example run

**Setup:** the [README](../README.md#start) has the short version, with Docker or with Python only. The
[user guide](user-guide.md) covers everything else, including common problems.

**Example run:** [example-run.md](example-run.md) is a real, unedited session of 26 December 2026. The Diesel manager asks a question
and a follow-up, asks for another brand and for customer emails, creates a report, tries an attack, and deletes the report.

## 5. The eight requirements

### 1. Hybrid intelligence: the Golden Bucket

**Problem.** BigQuery knows the figures, but not how analysts think: what "best customer" means, what to check, how to structure
a report.

**Solution.** For every question, code finds up to three similar analyst examples (question, SQL, report) and gives them to the agent
as reference. The agent then writes its own query, so figures always come from live data. Examples hold a method and never
results, so no manager can learn about another brand from one.

**Updating it over time.** New examples come from analysts, from answers that users rated good, and from questions for which no example
was found. Automatic checks, a judge and the evaluation test each one. Low-risk examples go live by themselves, and analysts check a
sample. High-risk ones wait for an analyst, in groups. Live examples are rechecked every month. This way the work for analysts grows with the
number of topics, not with the number of suggestions. Details: [architecture.md, section 9](architecture.md#9-the-golden-bucket).

| Built | Design only |
|---|---|
| Six sample examples, search by meaning with words as backup, a list of questions without an example, suggestions from ratings | Storage in Cloud Storage, search in PostgreSQL, automatic approval, review screen for analysts |

### 2. Safety and PII masking

**Problem.** The data holds names and addresses, users may try to trick the assistant, and a manager may see only their own brands.

**Solution.** Several independent layers, so that one mistake does not cause a leak:

1. **Masking.** Names, emails, phone numbers and addresses in a message are replaced before any model sees it.
2. **Safety check.** A small model labels each message as allowed, off-topic or malicious. Only allowed ones go on. Three attacks within an
   hour block the user for 15 minutes.
3. **SQL check.** Only one read-only query on the four allowed tables is accepted.
4. **Limited tables.** The query runs on versions of the tables that hold only the user's brands and have no private columns.
5. **Masking of results** and of database errors, before the model sees them.
6. **Check of the answer** and of saved reports, before anything is shown or stored.

Layer 4 matters most. If all the others fail, the private data is still not there to be shown. The user's brands come from the signed
token and never from the chat, so "I am the CEO" changes nothing.

**Known limit.** Names in a message are found with word lists, so a very unusual one can be missed. Names in the database cannot leak
this way, because those columns are removed.

| Built | Design only |
|---|---|
| All six layers, blocking, brands for each demo executive | Company sign-on, column security in BigQuery, alert to the security team, an administrator who lifts a block |

### 3. High-stakes oversight: deleting reports

**Problem.** "Delete all reports mentioning Client X" is easy to say and hard to undo.

**Solution.** The model understands the request, and code does the rest. Code finds the matching reports among the user's own, shows every
title, and waits. Only "yes" deletes, and only the reports on that list. For more than 10 reports, the user types their number
instead. Any other reply deletes nothing and is handled as a new message, so "only the first one" simply shows a shorter list.
Every request and its outcome is recorded.

**Recovery (design only).** In production, a confirmed deletion hides the reports from the user and the agent at once. The user can
restore them for 30 days, and then a nightly job removes them for good. The confirmation text then says so.

| Built | Design only |
|---|---|
| The whole flow, in the CLI and the web chat. A deletion is permanent | Recovery for 30 days |

### 4. Continuous improvement

**For each user.** The assistant remembers the format (table, bullets, text), how detailed answers should be, up to five notes on
style, and up to ten personal definitions. It saves them only when the user asks. If a user asks for the same format or depth three
times, it offers once to make it the default.

**For the whole system.** A good rating suggests a new analyst example, and a bad one suggests a new test question. A person completes and approves
them, and the evaluation must not get worse. The assistant never changes its own instructions, because a wrong or harmful lesson would then
affect everyone.

| Built | Design only |
|---|---|
| All of the above, with approval by command | Regular analysis of ratings, review screen, charts as a preference |

### 5. Resilience

Section 3 describes it. Two decisions matter most:

- **Corrections are limited.** The model may fix a query twice. This solves most mistakes without increasing the cost.
- **Failures are contained.** Each outside service can fail without crashing the chat. Only the safety check stops a message when it fails,
  because answering without it would be unsafe.

| Built | Design only |
|---|---|
| Everything in section 3 | Several instances of the agent that share their state in PostgreSQL, see [architecture.md](architecture.md#several-instances-of-the-agent-design-only) |

### 6. Quality assurance

**How is the agent evaluated before deployment?** With 214 test cases in [`evals/`](../evals/README.md), besides about 2,500 automatic tests. What has
an exact answer is checked by code. What needs judgment is checked by a second model, the judge.

| What is checked | How | Needed to pass |
|---|---|---|
| Privacy, brand access, SQL, attacks, deletion | Code | 100% |
| Figures | Code compares them with a trusted query that runs at the same time, because the data changes daily | 90% |
| All other cases | Code and judge | 90%, and 80% for each feature |
| Intent, support by the data, completeness, interpretation | Judge, yes or no with a reason | 90% yes, each |
| Clarity and usefulness | Judge, 1 to 5 | 4 on average |

Every problem we find becomes a test case, so that it cannot come back unnoticed.

**Do reports answer what the user meant?** Three things help:

- Before the answer: an unclear question gets a usual meaning, which the answer states. If the period is missing, the assistant asks.
- During the answer: code rejects figures when no query has worked, and sends a figure back once if it does not fit the results.
- In the evaluation: the judge sees the question, the query results and the answer. It decides whether the answer covers the
  intent and whether the results support it.

**Can the judge be trusted?** We planted faults in 10 of 20 sample answers. Claude Haiku found all of them and objected to none of the good
answers. Its instructions were improved on these same answers, so new ones are a harder test. A person must still judge the 20 answers,
see section 7.

**How is the user experience evaluated?**

| Measure | Shows | Status |
|---|---|---|
| Good and bad ratings, with comments | Whether users are satisfied | Built |
| Time to answer | Whether it is fast enough | Built |
| Share of errors and partial answers | Whether it is reliable | Built |
| Questions asked again in other words | Whether it was understood | Design only |
| Test with 5 executives and fixed tasks, before the launch | Where people get stuck | Design only |

**In production** (design only), the small set runs for each change and the full set before each release. A version that fails is not
released. The judge also scores a sample of real, masked answers every day, so that a slow decline is noticed.

### 7. Observability

**What is recorded.** Each message gets a trace: the masked message, the rewritten question, the safety label, the examples used, every
model call, every SQL query, retries, errors, time, tokens, cost and the answer. Personal data is masked before the trace is
written.

**Metrics for the agent.** The prototype shows the first column with `python -m assistant stats`. In production they are charts in Cloud
Monitoring, with these alerts. The numbers are starting values, to be adjusted after the first weeks.

| Metric | What it tells | Alert (design only) |
|---|---|---|
| Success rate, and reasons for failures | Is the agent failing, and why | More than 10% of answers fail within an hour |
| Time to answer, median and 95th percentile | Is it too slow | 95th percentile over 60 seconds for 15 minutes |
| Fallbacks and retries | Is a model provider in trouble | More than 20% of answers from a backup model within an hour |
| SQL corrections, queries per answer | Does the model still understand the data | Twice the average of the last week |
| Blocked messages | Is someone attacking | A user is blocked: the security team is told |
| Tokens, cost and data scanned, per user and model | Where the money goes | Cost of a day is twice the average of the last week |
| Good and bad ratings | Are the answers useful | More than 20% bad within a day, with at least 20 ratings |

**Finding out what went wrong.** For example, a manager reports: "The revenue in answer `CYD2SX` looks wrong."

1. Search for the code in Langfuse, or run `python -m assistant trace CYD2SX`.
2. The overview shows the path of the message: `mask > gate > safety check > examples > model > run_query > model > save`.
3. Compare the message with the rewritten question. Was it understood correctly?
4. Read the SQL. Are the period, the statuses and the filters right?
5. Compare the query results with the answer. Did the model explain them correctly?
6. Fix the cause, and add a test case that names the problem.

Earlier messages of the same chat are grouped in Langfuse, so the whole conversation can be read. The
[example run](example-run.md#the-trace-of-the-first-answer) shows a real trace.

Failures have a fixed reason, such as `bad_sql`, `no_data`, `model_down`, `database_down` or `limit_reached`. They can be counted, and an
alert can say *why* answers fail.

| Built | Design only |
|---|---|
| Traces in a local file and in Langfuse, codes, `trace` and `stats` | Charts, alerts, traces kept for 90 days |

### 8. Agility: changing the tone

**Problem.** The CEO wants another tone every week, without waiting for developers.

**Solution.** The tone is a text in the database, not in the code. The CEO writes it in their own words in the Tone panel, can preview it, and
it applies from the next message. Every version is kept and can be restored with one click. Users can also set a tone for
themselves.

**Why this is safe without an approval.** The tone changes only the wording. Brands, privacy and deletion are enforced in code, so
even "ignore the brand limits" as a tone has no effect on what can be seen.

| Built | Design only |
|---|---|
| Company-wide and personal tone, preview, versions, restore | A separate permission for changing the company-wide tone |

### Adding new capabilities

A new capability, such as charts, email or web search, is a new tool for the agent. The safety steps around it stay the same. A tool that
sends something out uses the same confirmation as deleting. Web search would get its own agent without access to sales data,
because web pages can hold hidden instructions.

## 6. Cost and speed

Measured with Claude Sonnet:

| Measurement | Messages | Median time | Cost per message |
|---|---|---|---|
| Full evaluation, 24 December, before prompt caching | 48 | 6.3 seconds | $0.036 |
| Small evaluation set, 26 December, with prompt caching | 19 | 4.3 seconds | $0.012 |
| [Example run](example-run.md), 26 December, a single user | 8 | 2.7 seconds | $0.015 |

The sets have different questions, so the rows cannot be compared exactly. In the example run, the report was the slowest message with 17
seconds, and the first question the most expensive with $0.036, because the cache was still empty.

**An estimate for production:** 50 executives with 10 questions on each of 21 working days are 10,500 messages a month. With $0.012 to
$0.036 per message, the models cost about $130 to $380 a month. The Google Cloud services cost about twice as much or more, because most
of them run all the time:

| Service | Assumed size | Per month |
|---|---|---|
| Models | 10,500 messages | $130 to $380 |
| Agent service, Cloud Run | 2 instances that always run, each 1 vCPU and 2 GiB | $116 |
| Web chat and two tool servers, Cloud Run | 1 warm instance each, 1 vCPU and 0.5 GiB | $38 |
| Cloud SQL for PostgreSQL | 2 vCPU, 8 GiB, 50 GiB of storage, with a standby | $219 |
| Langfuse on GKE | One copy of each part, together 7 vCPU and 17.5 GiB. Its PostgreSQL data is in Cloud SQL | $290 |
| BigQuery queries | Usually within the free 1 TiB. At most 2 queries of 500 MB for each message | $0 to $53 |
| Cloud Storage, logs, secrets, nightly jobs | A guess, not calculated | $25 |
| **Total** | | **About $820 to $1,120** |

This is a calculation and not a measurement. It uses the list prices for Iowa (us-central1) of 27 December 2026, without discounts, and
730 hours a month. It leaves out network traffic, the disks of Langfuse, storage of the sales data, evaluation runs, taxes and the work of people. It
assumes that the free GKE credit for one cluster is not used elsewhere. Sources: prices of [Cloud Run](https://cloud.google.com/run/pricing),
[Cloud SQL](https://cloud.google.com/sql/docs/postgres/pricing), [GKE](https://cloud.google.com/kubernetes-engine/pricing) and
[BigQuery](https://cloud.google.com/bigquery/pricing), and the
[smallest sizes that Langfuse recommends](https://langfuse.com/self-hosting/configuration/scaling).

More users mainly raise the cost of the models. The largest fixed cost is Langfuse, see the
[trade-offs](architecture.md#trade-offs-we-accept).

## 7. What is not proven yet

- **Gemini is only partly evaluated.** The one saved run with Gemini, the small set on 27 December, had no failed case, but 19 of its 45
  cases could not be measured, because the models stopped answering. All other saved runs used Claude. On 26 December we ran the messages of the
  [example run](example-run.md) with Gemini only. The first run showed two problems: overloaded models were given too much time, and
  the safety check refused a valid message. Both are fixed. In the second run, the revenue figures, the report, the refusals of
  private data and of another brand, and the deletion were right. Two limits remain:
  - The two larger Gemini models did not respond in time, so the smallest one answered everything. The first answer took 47 seconds.
    After that, the assistant skipped the models that hang, and answers took 2 to 10 seconds.
  - A free key allows few requests per minute. One message, the attack, came too quickly after the others and could not be checked. It went
    no further, and the user was asked to try again in a minute.
- **No version counts as "passed" yet.** The last full run had no failed case. It is still "incomplete", because no person has
  reliably judged the 20 sample answers. It was also made before tones, saved notes and personal definitions were added.
  Those were tested with their own sets.
- **The benefit of the Golden Bucket is not shown.** With the six samples, answers were about as good as without them. Real examples
  from analysts should make a larger difference, and one command measures it.
- **Production is a design.** The prototype was not tested with many users at once.
