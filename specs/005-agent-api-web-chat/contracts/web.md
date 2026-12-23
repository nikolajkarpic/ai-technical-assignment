# Contract: web app

## Next.js server

| Route | Does |
|---|---|
| `/` | The page |
| `GET /api/executives` | A list of `id`, `name`, `all_brands` and `brands` from `executives.toml` |
| `/api/agent/[executive]/[...path]` | Signs a token for this executive and forwards to the agent API. Unknown executive: 404 |

The forwarding route passes on only the method, path, JSON body and response. It sends no browser cookies or
headers to the API. Changes need `Content-Type: application/json` and a matching `Origin`. If the API cannot be
reached, it answers 502 with a plain message.

## Page

| Part | Shows |
|---|---|
| First screen | The executives with their brands, and "Demo: this is not a login" |
| Top bar | The executive and a menu to switch |
| Sidebar | New chat, chats, reports. Empty lists say so. Loaded again after each `result` and deletion |
| Chat | Messages, progress steps, Stop button, example questions in a new chat |
| Report panel | Title, date, "incomplete" mark, text, Copy, Close |
| Deletion card | Number, titles with dates, "permanent", number field above 10 reports, Confirm, Cancel |

| `TurnResult` | Shown as |
|---|---|
| `answer` | Formatted text |
| `report` | Formatted text with title |
| `question` | Text with a button for each choice |
| `declined`, `refused` | Neutral notice |
| `partial`, or `missing` is set | The answer and a "What is missing" box |
| `failed` | Notice with the short code |
| `stopped` | "Stopped" |
| Any, if `saved_report_id` is set | Also "Saved to your reports" |

- Progress uses a polite live region. When a result arrives, only its start is announced, not a whole report.
- After sending, focus stays in the message box. When a deletion card appears, focus moves to the card, not to
  Confirm.
- Links in answers are shown as text. Images are not loaded.
