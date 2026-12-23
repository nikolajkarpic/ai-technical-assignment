# Contract: additions to the agent core

Additions to the [service contract of spec 001](../../001-cli-assistant/contracts/service.md). Existing calls
keep working unchanged.

| Function | Change |
|---|---|
| `start_for(scope)` | New. As `start`, but with a `Scope` from a verified token. No access raises `LookupError`. `start(user_id)` uses it |
| `read_chat(session, chat_id)` | New. `ChatInfo` and messages of an own chat, or None. Changes nothing |
| `send(…, on_message)`, `confirm(…, on_message)` | New optional function. Receives the masked message and whether something was replaced, as soon as masking is done. If it fails, the turn continues |
