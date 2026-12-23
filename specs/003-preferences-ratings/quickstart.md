# Quickstart and validation: Preferences and Ratings

Set-up as in [spec 001](../001-cli-assistant/quickstart.md) and [spec 005](../005-agent-api-web-chat/quickstart.md).

## Automatic checks

```bash
pytest                              # offline
npm run test:e2e                    # in web/, scripted models
python -m evals preferences         # live
python -m evals golden              # nothing else got worse
```

The evaluation uses Claude. `python -m evals preferences --provider gemini` checks the setup that the client uses.

## Check by hand

| # | Do this | Expected |
|---|---|---|
| 1 | As `ceo`: "Always show me tables", then restart and ask for revenue by category last month | A table |
| 2 | The same question as `diesel_manager` | Not affected |
| 3 | "Keep answers short from now on", then "Write a report on last quarter" | Four parts, each short, with the period |
| 4 | "What are my preferences?", then "Forget them" | Shown, then reset |
| 5 | `/good` after an answer with figures, `/bad too long` after another | Thanked. `trace <code>` shows it |
| 6 | `python -m assistant suggestions` | One example and one test question, without text from an answer |
| 7 | Approve both, start the chat and run `python -m evals from_ratings` | No message in the chat. One unfinished case is reported |
| 8 | Complete the draft but leave a brand name in it, set it to `approved` | Not used. `suggestions` says why |
| 9 | Web chat: rate good, click again, rate bad with a comment, reopen the chat | Chosen, removed, chosen with a comment field, still chosen |
| 10 | "Show this as a table" after three answers in different chats, then ask something else | One offer, never again |
| 11 | The same in a fresh database, then "yes" to the offer | Saved, and the user is told |

After rows 7 and 8, undo the changes to the two files with Git.
