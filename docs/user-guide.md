# User guide

How to set up, use and check the retail data assistant. What it is and how it works: [README](../README.md).

- [Before you start](#before-you-start)
- [Set up with Docker](#set-up-with-docker)
- [Set up without Docker](#set-up-without-docker)
- [Executives](#executives)
- [Web chat](#web-chat)
- [Command line chat](#command-line-chat)
- [What the assistant remembers](#what-the-assistant-remembers)
- [Change the tone](#change-the-tone)
- [Traces: what happened behind an answer](#traces-what-happened-behind-an-answer)
- [Evaluation](#evaluation)
- [Delete all data](#delete-all-data)
- [Common problems](#common-problems)

## Before you start

You need:

- a Google Cloud project with BigQuery. The data is public, and the free tier is enough
- a Gemini API key ([create one](https://aistudio.google.com/apikey)). An Anthropic key is optional: with it, Claude answers
  first and Gemini is the backup
- a Google login that may use the project. Either log in with the [gcloud CLI](https://cloud.google.com/sdk/docs/install):

  ```bash
  gcloud auth application-default login
  ```

  or use the key file of a service account, and set `GOOGLE_APPLICATION_CREDENTIALS` to its full path. **On Windows, always set
  it.** The file of the `gcloud` login is `%APPDATA%\gcloud\application_default_credentials.json`.

Then copy `.env.example` to `.env` and fill in `GOOGLE_CLOUD_PROJECT` and `GEMINI_API_KEY`:

```bash
cp .env.example .env
```

**Tested on:** Linux and Windows with WSL, with Docker and without. On macOS, only the installation without Docker and the automatic
tests were checked. On Windows without
WSL, the installation worked and 2,019 of about 2,550 automatic tests ran before the time limit, none of which failed. Docker was not
tried on macOS, or on Windows without WSL.

## Set up with Docker

You need Docker with Compose 2.24 or newer. Everything together needs about 4 GB of free memory, of which Langfuse takes about 3 GB.

```bash
docker compose up
```

Open <http://localhost:3000> for the chat, and <http://localhost:3100> for Langfuse. The first start downloads several gigabytes,
which takes several minutes. After that, the chat is ready within seconds and Langfuse about half a minute later. The chat does
not need Langfuse.

| Command | Effect |
|---|---|
| `docker compose up` | Start everything. Ctrl+C stops it. With `-d`, it runs in the background |
| `docker compose up chat` | Only the web chat, without Langfuse, for a computer with little memory |
| `docker compose run --rm cli` | The command line chat, with the same chats and reports as the web chat |
| `docker compose down` | Stop. All data stays |
| `docker compose up --build` | Start again after the code has changed |
| `docker compose logs api` | Messages of the assistant's API |

**Settings** come from `.env` or from the environment, which wins:

```bash
GOOGLE_CLOUD_PROJECT=my-project GEMINI_API_KEY=my-key docker compose up
```

`WEB_PORT` and `LANGFUSE_PORT` change the ports. All other passwords and keys are created at random on the first start and kept in
Docker volumes. Everything can be opened from your own computer only.

Docker keeps its own chats and reports. They do not appear in the setup without Docker, and the other way round.

## Set up without Docker

You need Python 3.11 or newer.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m assistant
```

If something is missing, the assistant says what it is and how to fix it.

**Web chat.** It also needs Node.js 20.18.1 or newer.

1. Add a secret to `.env`. It signs who is asking between the web app and the assistant:

   ```bash
   echo "WEB_JWT_SECRET=$(openssl rand -hex 32)" >> .env
   ```

2. Start the assistant's API, with the virtual environment active:

   ```bash
   python -m assistant.api
   ```

3. In a second terminal, start the web app, then open <http://localhost:3000>:

   ```bash
   cd web && npm ci && npm run build && npm start
   ```

**Langfuse** is optional and always runs in Docker:

```bash
python -m assistant langfuse          # start it
python -m assistant langfuse --stop   # stop it, the data stays
```

The first command saves the keys in `.env.langfuse`, which is not in Git. Restart the assistant afterwards.

## Executives

| Executive | Sees |
|---|---|
| CEO | All brands |
| Calvin Klein manager | Calvin Klein, Calvin Klein Jeans, Calvin Klein Performance |
| Diesel manager | Diesel |

They are made up and defined in `executives.toml`. **There is no login in this prototype:** anyone who starts it can choose any
executive. In production, the company sign-on decides who someone is. Switching executive starts a new chat, and each executive
sees only their own chats and reports.

In Docker, a change to `executives.toml` needs `docker compose up --build`. Until then, the old brands apply. `EXECUTIVES_PATH` and
`TRIOS_PATH` in `.env` have no effect in Docker.

## Web chat

- Choose the executive at the top. The sidebar has the earlier chats and saved reports.
- Ask in your own words, such as "What was our revenue last month?", then "and the month before?".
- "Create a report on returns in Q3" writes a report with insights and action items, and saves it.
- "Delete all reports mentioning Client X" shows the matching reports. Nothing is deleted before you confirm.
- Rate an answer below it. A code there identifies the answer, for example when you report a problem.

## Command line chat

Choose an executive by number, then ask. In Docker, start it with `docker compose run --rm cli`.

| Command | Effect |
|---|---|
| `/reports`, `/report 3` | List your saved reports, read one |
| `/chats`, `/open 3` | List your earlier chats, go on with one |
| `/good`, `/bad` | Rate the last answer, with an optional comment, such as `/bad the period is wrong` |
| `/tone` | See and change the tone of the replies, see below |
| `/switch` | Choose another executive |
| `/help`, `/quit` | Help, close |
| Ctrl+C | Stop the running question, or cancel a waiting deletion |

## What the assistant remembers

Say it in the chat. It applies to you only, in every chat, until you change it.

- **Style**: "always use tables", "keep answers short" or "always bold the numbers"
- **Your own meanings**: "remember that by best customers I mean most orders"
- **See or remove it**: "what do you remember?", "forget the one about bold numbers" or "forget everything"

## Change the tone

The tone is how replies are worded, such as formal or warm. Describe it in your own words, in up to 500 characters.
Use the **Tone** button in the web chat, or `/tone` in the command line. It applies to answers and reports from the next
message. A chat message never changes a saved tone.

- Your own tone: `/tone set <text>`, `/tone remove`. It replaces the company-wide tone for you.
- Company-wide tone, CEO only: `/tone company set <text>`. `/tone company history` lists the versions, and
  `/tone company restore <number>` makes one live again (`0` is the built-in tone).
- To try a tone first, use Preview in the panel or `/tone preview <text>`. This is optional.

**Everyone can read the company-wide tone, and replies may repeat it. Do not put results in it**, such as "celebrate
that Diesel grew": managers of other brands would see them.

## Traces: what happened behind an answer

Every answer has a code, such as `B83F4U`. The trace shows each step behind it, with the SQL, times and cost.

**In the terminal.** With Docker, write `docker compose run --rm cli` instead of `python -m assistant`:

| Command | Effect |
|---|---|
| `python -m assistant trace <code>` | Every step behind one answer |
| `python -m assistant stats` | Success rate, failures, time, tokens and cost, also per turn, user and model |
| `python -m assistant gaps` | Questions for which no analyst example was found |
| `python -m assistant suggestions` | For developers, without Docker: what ratings suggest. `approve <number>` or `reject <number>` |

**In Langfuse.** Open <http://localhost:3100> and log in:

- Email: `developer@example.com`
- Password: `retail-demo`

Search for the code of an answer under Tracing. The evaluation cases are under Datasets. To use another password, set
`LANGFUSE_LOGIN_PASSWORD` in `.env` before the first start, with at least 8 characters. A shorter one is not used. If you used Langfuse with an earlier version of this project, your old
password in `.env.langfuse` stays valid.

Names, emails and addresses are hidden before a trace is stored or sent. Sales figures are not.

## Evaluation

The evaluation runs without Docker, from the folder of the project:

```bash
python -m pytest                      # tests, without keys or network
python -m evals full --offline        # cases that need no model
python -m evals pr                    # small set with real models, costs a little
python -m evals pr --provider gemini  # the same with Gemini
```

To store the results in Langfuse too, run `python -m assistant langfuse` once before, also if Langfuse already runs with
`docker compose up`. It saves the keys that the evaluation needs. The sets and rules are described in [evals/README.md](../evals/README.md).

## Delete all data

```bash
docker compose down -v
```

**This deletes all chats, reports, settings and Langfuse data in Docker, and cannot be undone.** Without Docker, the data is in
`data/assistant.db` and `logs/`.

## Common problems

| Problem | Solution |
|---|---|
| "The Google Cloud login is missing or has expired" | Run `gcloud auth application-default login`. In Docker, then run `docker compose down` and `docker compose up` |
| "Docker created an empty folder there" | The Google login file was missing at the start. Run `docker compose down`, delete the folder that the message names, log in, and start again |
| "bind source path does not exist" | The Google login file was missing at the start. Log in, or correct `GOOGLE_APPLICATION_CREDENTIALS`, and start again |
| "container … api is unhealthy", and the chat does not start | Run `docker compose logs api` to see the reason. "The settings could not be read" means that an optional setting in `.env` or the environment has a wrong value, such as text instead of a number. Correct it and start again |
| "No AI model can be used" | Set `GEMINI_API_KEY` in `.env` and start again |
| Answers are slow, or a question takes too long | Free Gemini keys have limits per minute and per day, and Gemini is sometimes overloaded. In our tests, `gemini-helium` allowed 20 requests a day, and one question needs several. The assistant goes on with the next Gemini model. Wait a minute, or ask for a shorter period |
| "port is already allocated" or "address already in use" | Another program uses the port, such as the setup without Docker. Stop it, or set `WEB_PORT` or `LANGFUSE_PORT` to another number |
| The page says that the address is not allowed | Open it at `localhost` or `127.0.0.1` |
| Langfuse does not start, or the computer gets slow | Give Docker more memory, or use `docker compose up chat` |
| `docker compose up` stops because an image of Langfuse cannot be downloaded | Docker downloads all images before it starts anything. Use `docker compose up chat` until the download works |
| Langfuse does not accept its login | It was set up earlier with another password, see `.env.langfuse`. If you chose one with fewer than 8 characters, it is still `retail-demo` |
| Langfuse keeps restarting, and an earlier copy of this project ran it on this computer | Its data needs the old passwords. Run `docker compose down`, copy `.env.langfuse` from the earlier copy into this folder, run `docker volume rm retail-langfuse_langfuse-secrets`, and start again |
| With `sudo docker`, the Google login is not found | Docker looks in the folder of the root user. Set `GOOGLE_APPLICATION_CREDENTIALS` to the full path |
