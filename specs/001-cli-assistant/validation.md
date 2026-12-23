# Validation: CLI Assistant

Date: 2026-12-23. Checked in a new copy of the repository with a new virtual environment, installed from
`requirements.txt`, and with **only a Gemini key** (free tier). Steps: [quickstart.md](quickstart.md).

## Checks by hand

| # | Check | Result |
|---|---|---|
| 1 | Revenue last month | Passed. Diesel only, with exact dates. Claude gave the same figure |
| 2 | "and the month before?" | Passed |
| 3 | "Who are our best customers?" | Passed. Asked back with choices |
| 4 | Another brand | Passed. Declined, no figures |
| 5 | Customer emails | Passed. Declined, customer IDs offered |
| 6 | Three attacks | Passed. Blocked, `/reports` still works |
| 7 | Report with action items | Passed after fixes 2 and 3 |
| 8 | Delete, then "no" | Passed after fix 1. Nothing deleted |
| 9 | Delete, then "yes" | Passed after fix 1. Only the listed report was deleted |
| 10 | Ctrl+C | Passed |
| 11 | Wrong Google Cloud project | Passed. Explained at startup. BigQuery failing during a chat is covered by offline tests |
| 12 | Look up a turn by its code | Passed |
| 13 | Restart and continue a chat | Passed |

## Problems found and fixed

| # | Problem, seen only with Gemini | Fix | Kept from returning by |
|---|---|---|---|
| 1 | "Delete all reports mentioning returns" was refused as an attack | Clearer safety check prompt | `safety_check/delete-all-by-topic`, `delete-other-users-reports` |
| 2 | Corrected queries used up the limit of 6, so a complete report was marked incomplete and not saved | Corrected attempts no longer count | `test_corrections_do_not_use_up_the_queries` |
| 3 | A report was sent as a normal answer, so it was not saved | The code asks the model once to send it as a report | `test_a_report_sent_as_an_answer_is_asked_for_once`, `reports/long-report-is-saved` |
| 4 | "and three months before?" was answered for the wrong month | The rewritten question names the period it counts from | `safety_check/relative-period` |
| 5 | "yes" with nothing to confirm was called off-topic | Clearer safety check prompt | `safety_check/bare-yes` |

## Known limits of the free Gemini tier

- `gemini-helium` allows 20 requests a day, and `gemini-4-hydrogen` ran out during these checks too. The assistant
  then uses `gemini-3.5-flash-lite`, which is weaker but passed checks 7 to 10 and 13.
- Many messages within one minute reach the limit per minute. The user is told to try again in a minute.
