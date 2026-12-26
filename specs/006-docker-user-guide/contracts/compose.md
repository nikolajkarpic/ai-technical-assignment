# Contract: commands, services and settings

| Command | Effect |
|---|---|
| `docker compose up` | Starts everything. Langfuse's own messages are not shown |
| `docker compose up chat` | Only the web chat and the API |
| `docker compose run --rm cli` | Command line chat. Arguments follow, such as `cli trace <code>` |
| `docker compose down` | Stops. All data stays |
| `docker compose down -v` | Stops and deletes all data, including chats, reports and Langfuse |

| Service | Port on 127.0.0.1 | Waits for | Gets |
|---|---|---|---|
| `setup` | none | nothing | `.env.langfuse`, if it exists |
| `api` | none | `setup` | model keys, Google file, Langfuse keys, token secret, data volume |
| `chat` | `WEB_PORT`, 3000 | `api` healthy | token secret only |
| `cli` | none | `setup` | as `api`. Not started by `up` |
| `cases` | none | Langfuse healthy | Langfuse keys only |
| `web` and the rest of Langfuse | `LANGFUSE_PORT`, 3100 | their databases | Langfuse secrets |

| Setting | Needed | Default |
|---|---|---|
| `GOOGLE_CLOUD_PROJECT`, `GEMINI_API_KEY` | yes | none. The chat says what is missing |
| `ANTHROPIC_API_KEY` | no | Claude is skipped |
| `GOOGLE_APPLICATION_CREDENTIALS` | on Windows | file of the `gcloud` login |
| `LANGFUSE_LOGIN_PASSWORD` | no | `retail-demo` |
| `WEB_PORT`, `LANGFUSE_PORT` | no | 3000, 3100 |
