# Validation: Agent API and Web Chat

Date: 2026-12-23. Checked with **only a Gemini key** (free tier), live BigQuery, the production build of the web app
and headless Chromium. The checks were run by a script. Steps: [quickstart.md](quickstart.md).

| # | Check | Result |
|---|---|---|
| 1 | Choose an executive first | Passed |
| 2 | Revenue last month, as the Diesel manager | Passed. Steps after 0.1 s, answer after 5 s, Diesel only |
| 3 | Report, with a reload after 8 seconds | Passed. It went on and arrived once, saved |
| 4 | Stop | Passed. Stopped after 0.1 s, the next question worked |
| 5 | Read another chat while a question runs | Passed. The busy chat is named |
| 6 | "What did John Smith buy?" | Passed. `[NAME_1]` with a note. The name is not in the traces |
| 7 | Delete, then Cancel. Again, then Confirm | Passed. Nothing deleted, then exactly the listed report |
| 8 | Reload while the list waits | Passed. Cancelled, and the chat says so |
| 9 | Switch to the CEO | Passed. New chat, none of the Diesel chats or reports |
| 10 | Continue a chat that was started in the CLI | Passed. The follow-up used the right month |
| 11 | API stopped | Passed. Plain message, the text stays in the box |
| 12 | Keyboard only | Passed for Tab order and visible focus. Asking, opening and closing a report: `web/e2e/history.spec.ts` |

Requests without a token or with a false one get 401.

## Not checked

- A real screen reader, and browsers other than Chromium
- Running in Docker (spec 006)
