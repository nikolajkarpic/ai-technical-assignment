# Quickstart and validation: Agent API and Web Chat

## Needed

- The setup of [spec 001](../001-cli-assistant/quickstart.md)
- Node.js 20.18.1 or newer
- `WEB_JWT_SECRET` in the root `.env`, for example from `openssl rand -hex 32`

## Start

```bash
python -m assistant.api                          # terminal 1, http://127.0.0.1:8000
cd web && npm ci && npm run build && npm start   # terminal 2, http://localhost:3000
```

## Automatic tests

```bash
pytest                          # offline, includes the API
cd web && npx playwright install chromium && npm run test:e2e   # offline, fake models
```

## Check by hand

With only the Gemini key set.

| # | Do this | Expected |
|---|---|---|
| 1 | Open the page | Choose an executive first, brands are listed, "not a login" |
| 2 | As the Diesel manager: "What was our revenue last month?" | Progress steps, then the whole answer, Diesel only |
| 3 | Ask for a quarterly report and reload after 10 seconds | Same executive and chat, progress continues, the report arrives |
| 4 | Ask a question and press Stop | "Stopped", the next question works |
| 5 | While a question runs, open another chat | It can be read, sending is off, the busy chat is named |
| 6 | "What did John Smith buy?" | The own message changes to `[NAME_1]`, with a note |
| 7 | "Delete all my reports", then Cancel. Again, then Confirm | Nothing deleted, then exactly the listed ones |
| 8 | The same, but reload while the list waits | Cancelled, and the chat says so |
| 9 | Switch to the CEO | New chat, no Diesel chats or reports |
| 10 | Open a chat that was started in the CLI | Messages shown, a follow-up works |
| 11 | Stop the API and send a message | Plain message, the page stays usable |
| 12 | Use the page with only the keyboard | Everything can be reached, focus is visible |

## Check the access rules directly

```bash
curl -i http://127.0.0.1:8000/chats                              # 401
curl -i -H "Authorization: Bearer x.y.z" http://127.0.0.1:8000/chats   # 401
```

Details: [contracts/api.md](contracts/api.md), [contracts/web.md](contracts/web.md).
