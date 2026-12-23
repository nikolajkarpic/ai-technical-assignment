# Contract: service

The only way into the assistant. The CLI uses it now, the API in spec 005.

| Function | Input | Output |
|---|---|---|
| `start(user_id)` | Demo executive | Session with a `Scope` and a new chat |
| `send(session, text, on_progress)` | Message, function that receives progress texts | `TurnResult` |
| `confirm(session, request_id, answer)` | The user's reply to a deletion list | `TurnResult` |
| `stop(session)` | | Ends the running turn, or cancels a waiting deletion |
| `list_chats(session)` | | The user's own chats, last used first |
| `open_chat(session, chat_id)` | Chat number | A session that goes on with the chat, and its messages. `None` if it is not the user's. A new chat if the user's brands have changed |
| `list_reports(session)`, `open_report(session, report_id)` | Report number | The user's own reports. `None` if it is not the user's |

Rules:

- `send` always runs in this order: block check, length check, masking, safety check, agent, output check,
  storage, trace. No step can be skipped.
- No function raises an error to the caller for a failed turn. Failures come back as a `TurnResult` with
  a message and a short code.
- One turn runs at a time per session. `stop` only affects the caller's own session.
- While blocked or paused, only the list and open functions work.
