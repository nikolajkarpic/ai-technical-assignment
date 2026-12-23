# Data model: Agent API and Web Chat

No new tables and no migration. Chats, messages, reports, blocks and deletion requests are those of
[spec 001](../001-cli-assistant/data-model.md).

## Identity token (signed by Next.js, verified by the API)

| Claim | Value |
|---|---|
| `iss`, `aud` | `retail-web`, `retail-agent-api` |
| `sub`, `name` | Executive ID and display name |
| `all_brands`, `brands` | The access, checked by the existing `Scope` model: one or the other |
| `iat`, `exp` | Valid for 60 seconds |

Anything missing, changed, expired or without access gives 401 and no data.

## In the memory of the API

| Object | Fields |
|---|---|
| `UserState`, one per executive | `session` (from the core), `run` (the last one, or none) |
| `Run` | `run_id` (random), `session` (it holds the chat number, and stays the same if the user opens another chat), `events` (list), `task`, `followers` (open streams), `shown` (a stream has sent the result) |

Rules:

- The scope of the session must equal the scope in the token of each request. If the brands have changed, the
  running question is stopped and a new session starts.
- A new run replaces the last one only when that one has ended.
- `UserState` is found by the verified user only. A `run_id` of someone else gives 404.

## Events of a run

| Event | Data | Times |
|---|---|---|
| `message` | `text` (masked), `hidden` (whether something was replaced) | At most once |
| `progress` | `text` | Any number |
| `result` | `chat_id`, and the existing `TurnResult` | Exactly once, last |

`chat_id` can differ from the one asked for: if the user's brands have changed since the chat was held, the
core continues in a new chat.

## States of a run

```mermaid
stateDiagram-v2
    [*] --> running: message sent
    running --> done: answer, partial answer, failure or refusal
    running --> stopped: stop
    running --> waiting: deletion list ready, page is following
    running --> cancelled: deletion list ready, nobody follows within 10 seconds
    waiting --> deleted: valid confirmation
    waiting --> cancelled: cancel, new message, chat opened
    done --> [*]
    stopped --> [*]
    deleted --> [*]
    cancelled --> [*]
```

## In the browser tab (`sessionStorage`)

Executive ID and open chat number. Nothing else is kept, and no token.
