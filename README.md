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

## Set up

You need Python 3.11 or newer, a Google Cloud project with BigQuery, and a Gemini API key.

1. Install the packages:

   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Log in to Google Cloud, so that the assistant can query BigQuery:

   ```bash
   gcloud auth application-default login
   ```

3. Copy `.env.example` to `.env` and fill in `GOOGLE_CLOUD_PROJECT` and `GEMINI_API_KEY`
   ([create a key](https://aistudio.google.com/apikey)). `ANTHROPIC_API_KEY` is optional: with it, Claude
   answers first and Gemini is the backup.

4. Start the chat and choose an executive:

   ```bash
   python -m assistant
   ```

If something is missing, the assistant says what it is and how to fix it.

### Web chat (optional)

The web chat uses the same assistant, chats and reports as the command line. It also needs Node.js 20.18.1 or newer.

1. Add a secret to `.env`. It signs who is asking between the web app and the assistant:

   ```bash
   echo "WEB_JWT_SECRET=$(openssl rand -hex 32)" >> .env
   ```

2. Start the assistant's API, with the virtual environment active:

   ```bash
   python -m assistant.api
   ```

3. In a second terminal, build and start the web app, then open <http://localhost:3000>:

   ```bash
   cd web && npm ci && npm run build && npm start
   ```

Both listen only on your own computer.

### Langfuse (optional)

Langfuse shows every step of every answer, and compares evaluation runs. The assistant works the same without it. It needs
Docker with Compose, about 3 GB of memory, and several minutes the first time.

```bash
python -m assistant langfuse          # start it, and print the address and the login
python -m assistant langfuse --stop   # stop it, the data stays
```

It runs only on your own computer, at <http://localhost:3100>. The command writes random passwords to `.env.langfuse`, which
is not in Git. Then restart the assistant, ask something, and search in Langfuse for the code below the answer.
Private data is hidden before a trace is sent. Sales figures are not hidden.

**Free Gemini keys have daily limits.** In our tests, `gemini-helium` allowed 20 requests a day, and one
question needs several. There is also a limit per minute: after three or four quick questions, wait a minute. The assistant then continues with the next Gemini model, which can make answers slower
or simpler.

## Use

| Executive | Sees |
|---|---|
| `ceo` | All brands |
| `calvin_klein_manager` | Calvin Klein, Calvin Klein Jeans, Calvin Klein Performance |
| `diesel_manager` | Diesel |

The executives are made up and defined in `executives.toml`. **There is no login in this prototype**: anyone
who starts it can choose any executive, in the command line and in the web chat. The web app signs a token with the
brands of the chosen executive, and the API checks it. In production, the company sign-on issues that token.

| Command | Effect |
|---|---|
| `/reports`, `/report 3` | List your saved reports, read one |
| `/chats`, `/open 3` | List your earlier chats, go on with one |
| `/good`, `/bad` | Rate the last answer, with an optional comment, such as `/bad the period is wrong` |
| `/tone` | See and change the tone of the replies, see below |
| `/switch` | Choose another executive |
| `/help`, `/quit` | Help, close |
| Ctrl+C | Stop the running question, or cancel a waiting deletion |
| `python -m assistant trace <code>` | Show every step behind one answer. The code is below each answer |
| `python -m assistant langfuse` | Start Langfuse, to see the same steps in the browser |
| `python -m assistant stats` | Success rate, failures, time, tokens and cost, also per turn, user and model |
| `python -m assistant gaps` | Questions for which no analyst example was found |
| `python -m assistant suggestions` | For developers: what ratings suggest. `approve <number>` or `reject <number>` |

### Change the tone

The tone is how replies are worded, such as formal or warm. Describe it in your own words, in up to 500 characters.
Use the **Tone** button in the web chat, or `/tone` in the command line. It applies to answers and reports from the next
message. A chat message never changes a saved tone.

- Your own tone: `/tone set <text>`, `/tone remove`. It replaces the company-wide tone for you.
- Company-wide tone, CEO only: `/tone company set <text>`. `/tone company history` lists the versions, and
  `/tone company restore <number>` makes one live again (`0` is the built-in tone).
- To try a tone first, use Preview in the panel or `/tone preview <text>`. This is optional.

**Everyone can read the company-wide tone, and replies may repeat it. Do not put results in it**, such as "celebrate
that Diesel grew": managers of other brands would see them.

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
cd web && npx playwright install chromium && npm test && npm run test:e2e   # the web chat, no keys needed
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

- In the web chat, one question can run at a time for each executive. It goes on if you close the page. If the API is
  restarted, a running question is lost.
- The API runs as one process. Several copies would need shared state, which is design only.

## Read more

| Document | Content |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Production design, diagrams and reasons |
| [docs/framework-choice.md](docs/framework-choice.md) | Why PydanticAI |
| [docs/prompts.md](docs/prompts.md) | What each model call receives |
| [docs/build-plan.md](docs/build-plan.md) | What is built and what comes next |
| [REQUIREMENTS.md](REQUIREMENTS.md) | Requirements, with what is built and what is design only |
