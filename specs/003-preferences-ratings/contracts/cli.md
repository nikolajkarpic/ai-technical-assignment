# Contract: command line

**In the chat**

| Command | Effect |
|---|---|
| `/good [comment]`, `/bad [comment]` | Rates the last reply. If it cannot be rated: "There is no answer to rate." |

The last reply means the reply just shown in this session. After `/open` and `/switch` there is none.

**For developers**

| Command | Effect |
|---|---|
| `python -m assistant suggestions` | Open suggestions: number, type, question, how often rated, codes, comments, what to make general, "decided before". Also examples that are refused, and why |
| `python -m assistant suggestions approve <number>` | Adds the draft or unfinished case, and says which file to complete |
| `python -m assistant suggestions reject <number>` | Closes it |

An unknown or closed number changes nothing, says why and ends with exit code 1. `trace <code>` also shows the rating, and `stats` the
number of good and bad ratings.

`python -m evals ...` says how many unfinished cases it skipped.
