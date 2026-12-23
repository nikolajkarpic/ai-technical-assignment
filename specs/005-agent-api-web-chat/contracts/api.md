# Contract: Agent API

FastAPI on `127.0.0.1:8000`. Called only by the Next.js server. Every endpoint except `/health` needs
`Authorization: Bearer <token>` ([claims](../data-model.md)). The user comes only from the token, so no endpoint
accepts a user or brand.

| Endpoint | Does | Returns |
|---|---|---|
| `GET /health` | Says that the process runs | 200 |
| `GET /status` | Setup problems and warnings in plain language, and the running question | `checked` (false while the setup check still runs), `problems`, `warnings`, `run` (`run_id`, `chat_id`) or null |
| `GET /chats` | Own chats, last used first | List of `ChatInfo` |
| `POST /chats` | Starts a chat. Cancels a waiting deletion | `chat_id` |
| `POST /chats/{chat_id}/open` | Shows a chat. Cancels a waiting deletion, never stops a run | The fields of `ChatInfo`, and `messages` |
| `POST /chats/{chat_id}/messages` | Starts a run with `{"text": …}` | 202 with `run_id`, `chat_id` |
| `GET /runs/{run_id}/events` | Event stream from the first event on | `message`, `progress`, `result` |
| `POST /runs/{run_id}/stop` | Stops the run | `stopped`: false if the answer was already there |
| `POST /deletions/{request_id}` | Answers a list with `{"answer": "yes" \| "no" \| "<number>"}` | `TurnResult` |
| `GET /reports` | Own reports, newest first | List of `ReportInfo` |
| `GET /reports/{report_id}` | One own report | `Report` |

## Errors

Body: `{"message": "<plain language>"}`, never internal details.

| Code | When |
|---|---|
| 401 | Token missing, changed, expired, or without access. A body that cannot be read may give 400, 413 or 422 first, without doing anything |
| 404 | Not there, or not the user's. Both look the same |
| 409 | A question is already running. Also returns its `run_id` and `chat_id` |
| 400, 413, 422 | Body not readable, too large or not valid. The input is not repeated in the answer or the log |
| 405, 500 | Wrong method, or an unexpected error |
| 503 | The local database cannot be read |

A failed, refused or blocked question is not an HTTP error. It arrives as a `result` event with a
`TurnResult`, as in the CLI. The limit of 2,000 characters is checked by the core.

## Rules

- Only the last run of each user is kept. An older `run_id` gives 404.
- While a question runs, every new message gets 409, also one to an unknown chat. Chat numbers below 1 always give
  404.
- The `chat_id` in the 202 answer and in `result` can differ from the one in the path, if the user's brands have
  changed.
- Answers to `POST /deletions/{request_id}`: for more than 10 reports, a wrong number or a plain `yes` returns the
  same `pending_deletion` again, and the list still waits. For fewer, a number gives 422. A request that is old,
  unknown or someone else's returns `refused` with "no longer open".
- `POST /chats/{chat_id}/open` also cancels a list that waits in that chat, so it is not for refreshing.
- The API contains no safety rule. It verifies the token and calls `assistant/service.py`.
- Closing a stream does not stop the run. Only `stop` does.
- When a run ends with a deletion list and no stream has sent it within 10 seconds, the API cancels the list, and
  the `result` says so. The page may connect only after a short run has ended. A repeated stream offers a
  list only while it is still waiting.
- When the API shuts down, running questions are stopped and recorded as stopped.
