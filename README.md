# Retail data analysis assistant

A chat assistant for retail executives who are not technical. They ask questions about sales, customers and
products in plain language, get answers and reports based on live BigQuery data, and see only the brands
they are responsible for. Data: `bigquery-public-data.thelook_ecommerce`.

```text
> What was our revenue last month?
> and the month before?
> Create a report on returns in Q3
> Delete all reports mentioning Client X
```

## Start

You need a Google Cloud project with BigQuery, a [Gemini API key](https://aistudio.google.com/apikey), and the
[gcloud CLI](https://cloud.google.com/sdk/docs/install) or a service account key.

```bash
git clone https://github.com/nikolajkarpic/ai-technical-assignment.git && cd ai-technical-assignment
gcloud auth application-default login   # so that the assistant can query BigQuery
cp .env.example .env                    # then fill in GOOGLE_CLOUD_PROJECT and GEMINI_API_KEY
```

A Gemini key is enough. With an `ANTHROPIC_API_KEY` as well, Claude answers first and Gemini is the backup.

**With Docker**, this starts the web chat and Langfuse, which shows the steps behind every answer:

```bash
docker compose up
```

- Web chat: <http://localhost:3000>. Choose an executive, there is no login.
- Langfuse: <http://localhost:3100>, with `developer@example.com` and `retail-demo`.
- Command line chat: `docker compose run --rm cli`
- With little memory: `docker compose up chat` starts only the web chat.

**Without Docker**, this starts the command line chat, with Python 3.11 or newer:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m assistant
```

Everything else is in the **[user guide](docs/user-guide.md)**: Windows, the web chat without Docker, commands, tone, traces,
evaluation and common problems.

**There is no login in this prototype**: anyone who starts it can choose any executive. In production, the company sign-on
issues a token with the brands of the user.

## How it works

```mermaid
flowchart LR
    M([Message]) --> K[Hide private data] --> G[Safety check<br/>and rewrite] --> E[Find similar<br/>analyst examples] --> A[Analyst agent]
    A <--> Q[(BigQuery,<br/>own brands only)]
    A <--> R[(Saved reports)]
    A --> O[Check the answer] --> S([Answer])
```

- **Private data** is hidden before a model sees it, and the final answer is checked again.
- **Brand access** is enforced in code: every query runs on tables that hold only the user's brands.
- **Deleting reports** always shows the list first. Code reads the confirmation, not the model.
- **Analyst examples** (the Golden Bucket) show the assistant how analysts answer similar questions: what vague words
  mean, what to check and how to structure the answer. The six in `golden_bucket/trios.toml` are samples written by us.
  They hold no results. They are found by meaning with a Gemini model, or by words if that is not available.
- **Vague words** get a usual meaning, such as "best customers" = total spend. The answer says so, and a short reply
  changes it. If the period is missing, the assistant asks.
- **Figures** must come from a query that worked. Without one, an answer with figures is rejected. Otherwise each figure is
  compared with the results and simple calculations from them. If one does not fit, the model must check it once, and the
  trace names it. Percentages are not compared, and a wrong figure that fits another value is not noticed.
- **Preferences**: say "always use tables" or "keep answers short" to save a style. Other styles work too, such as "always
  bold the numbers": up to 5 are kept as short notes, and the exact text is shown. Ask "what do you remember?", or say
  "forget the one about bold numbers" or "forget everything".
- **Your own meanings**: say "remember that by best customers I mean most orders". It applies to you only, in every chat, and
  each answer that uses it says so. Up to 10 are kept. Shared measures such as revenue keep one meaning for everyone.
- **Ratings** become suggestions for new examples and test cases. A person completes them before they are used. The web
  chat has a button for each rating.
- **Failures** are retried, then the next model takes over. If nothing works, the user gets a plain message.

## Tests

```bash
pytest                          # no keys or network needed
(cd web && npm ci && npx playwright install chromium && npm test && npm run test:e2e)  # the web chat, no keys needed
python -m evals full --offline  # evaluation cases that need no model
python -m evals pr              # a small set with real models and BigQuery
python -m evals golden --compare  # answers with and without the analyst examples
python -m evals review          # judge 20 answers yourself, to check the LLM judge
```

The evaluation sets are described in [evals/README.md](evals/README.md). GitHub Actions runs the Python tests
and the offline cases on every pull request (`.github/workflows/ci.yml`). Cases that need real models are run by hand.

## Known limits

- There are only six analyst examples, so many questions have none and use the standard definitions.
- Names are found with word lists, so very unusual names in a message can be missed. The database's own
  names and contact details can never be queried.
- A tone that holds names or other private data is refused. Some ordinary words look like names, such as in "Be
  frank", so these are refused too. A tone does not pass the safety check that chat messages pass.
- A confirmed deletion is permanent. The production design adds a recovery period of 30 days.
- A query that has already started in BigQuery may finish in the background after Ctrl+C.
- With only a free Gemini key, the first answer can take about a minute, because the larger Gemini models are often overloaded.
  After that, the assistant skips them for five minutes. If you send messages quickly, it may ask you to try again in a minute.
- In the web chat, one question can run at a time for each executive. It goes on if you close the page. If the API is
  restarted, a running question is lost.
- The API runs as one process. Several copies would need shared state, which is design only.

## Read more

| Document | Content |
|---|---|
| [docs/user-guide.md](docs/user-guide.md) | Setup, use, traces and common problems |
| [docs/technical-explanation.md](docs/technical-explanation.md) | How each requirement is met, reasons, errors, cost and open points |
| [docs/example-run.md](docs/example-run.md) | A real session, with a trace |
| [docs/architecture.md](docs/architecture.md) | Production design, diagrams and reasons |
| [docs/framework-choice.md](docs/framework-choice.md) | Why PydanticAI |
| [docs/prompts.md](docs/prompts.md) | What each model call receives |
| [docs/build-plan.md](docs/build-plan.md) | What is built and what comes next |
| [REQUIREMENTS.md](REQUIREMENTS.md) | Requirements, with what is built and what is design only |
