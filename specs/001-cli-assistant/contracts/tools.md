# Contract: agent tools

No tool accepts a user, a brand or a confirmation from the model.

| Tool | Input | Output | Errors |
|---|---|---|---|
| `run_query` | `sql`, `purpose` (shown as progress) | `QueryResult` | Invalid SQL, empty the first time, too much data: `ModelRetry`. Forbidden or BigQuery down: `ToolFailed` |
| `save_report` | `title`, `text`, `version_of` (optional) | Report number | PII found: `ModelRetry` |
| `find_reports` | `text` or `this_conversation` | Numbers, titles, dates | None |
| `open_report` | `report_id` | Report | Not found or not the user's: `ToolFailed`, same message for both |
| `delete_reports` | one of `text`, `this_conversation`, `report_ids` | Deleted, cancelled or nothing found | Needs approval |

- A complete `Reply` of kind `report` is saved by our code. `save_report` is for "save that last answer".
- Limits per question: 6 queries, 2 corrections per query.
