# Data model: CLI Assistant

## Objects in code (Pydantic, `assistant/models.py`)

| Model | Fields |
|---|---|
| `Scope` | `user_id`, `name`, `brands` (list, or all). Cannot be changed after creation. Unknown user or no brands: no access |
| `GateResult` | `label` (allowed, off_topic, malicious), `reason`, `question` (only when allowed) |
| `Reply` | `kind` (answer, report, question, declined), `text`, `title`, `choices`, `missing`, `version_of` (changed reports only) |
| `QueryResult` | `columns`, `rows` (up to 20 plus the total count), `bytes_scanned` |
| `PendingDeletion` | `request_id`, `reports` (number, title, date), `needs_number` (more than 10) |
| `TurnResult` | `reply` or `pending_deletion` or `message`, `status`, `code` (only on failure) |
| `FailureReason` | bad_sql, no_data, model_down, database_down, limit_reached, blocked, stopped, internal_error |

Rules for `Reply`: a report needs a title; a question needs a text; a reply with `missing` is never saved
automatically.

## Tables (SQLite, `assistant/storage/`)

| Table | Columns |
|---|---|
| `chats` | id, user_id, title, brands, created_at, updated_at |
| `messages` | id, chat_id, turn_id, role, text (masked), model_history (JSON, masked), status, created_at |
| `reports` | id, user_id, chat_id, title, text (checked), version_of, incomplete, created_at |
| `deletion_requests` | id, user_id, chat_id, report_ids (JSON), status, created_at, answered_at |
| `safety_events` | id, user_id, label, created_at |
| `blocks` | id, user_id, reason, ends_at |

- Every query on chats, reports and deletion requests filters by `user_id`.
- Attacks are counted from `safety_events` in the last hour. Off-topic messages in a row are counted back
  to the last allowed message. Both survive restarts.
- `reports` has no update, only insert and delete.

## States

```mermaid
stateDiagram-v2
    [*] --> pending: list shown
    pending --> deleted: yes, or the right number
    pending --> cancelled: no, anything else, Ctrl+C
    pending --> cancelled: program closed, chat reopened
    deleted --> [*]
    cancelled --> [*]
```

## Turn record (one JSON line per turn)

`turn_id`, short `code`, chat, user, time, masked message, rewritten question, safety label, steps (model
calls, tool calls, SQL, retries, errors, duration), model that answered, tokens, estimated cost, data
scanned, status, failure reason, reply. Everything is masked before it is written.
