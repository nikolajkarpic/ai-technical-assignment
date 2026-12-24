# Decisions: Preferences and Ratings

Approved by the project owner on 2026-12-23. The plan must follow them.

## 1. Extend what exists

- **Decision**: new tables in the existing SQLite file, one new tool for the agent, and the rating logic in the shared core
  (`service.py`). Suggestions get a developer command next to `trace`, `stats` and `gaps`. No new library or service.
- **Why**: the CLI and the web chat must behave the same, and neither may hold rules of its own.
- **Rejected**: rating logic in the API, because the CLI would need a second copy.

## 2. The answering assistant recognizes style requests

- **Decision**: a tool, `set_preference`, tells our code the style and whether it is lasting. Code supplies the user, checks the
  value, saves or counts.
- **Why**: the assistant already reads the request. A missed one-answer request only delays the offer.
- **Rejected**: the safety check, because a second job could make it worse at its first.

## 3. A suggestion gets its question and queries from the trace file

- **Decision**: when a rating arrives, the core looks up the answer's record in the local trace file.
- **Why**: it already holds the masked question, every query and whether it worked, under the code that the reviewer uses.
- **Limit**: without the record, the rating is saved but creates no suggestion. The file is read from start to end, which is
  fine for a prototype. In production this comes from a database.
- **Rejected**: a second copy in the database with every answer, although most answers are never rated.

## 4. Code adds the offer below the answer

- **Decision**: after the third request, code shows a fixed sentence and records the offer only then.
- **Why**: the offer is made once, ever, so it must not be forgotten. It also must not end up in a saved report.
- **Rejected**: letting the model write it.

## 5. Short reports: clear instructions, checked by the evaluation

- **Decision**: the instructions say what each depth means for a report. Evaluation cases check the four parts and the period with
  Gemini and Claude. A check in code is added only if they show missing parts.
- **Why**: models name the parts differently, so a strict check would reject good reports. This is quality, not safety.
- **Rejected**: a check of the headings from the start.

## 6. A brand name blocks an example, unless a person confirms the word

- **Decision**: an approved example with a word from our brand list is not used, unless the example lists that word in
  `not_brands`.
- **Why**: many brands are normal words. Three of our six samples contain one ("fashion", "changes", "wanted"). This way a real
  brand is never missed, and every exception is visible in Git.
- **Rejected**: ignoring brands that are normal words, because real ones would slip through.

## 7. Approval in two steps, through files in Git

- **Decision**: approving adds a draft to `golden_bucket/trios.toml`, or an unfinished case to `evals/cases/from_ratings.toml`. A person
  completes it, changes its status and runs the evaluation on their own computer. They commit it only if nothing got worse.
  (Order corrected on 2026-12-24: the evaluation does not use a draft, so it could not test one.)
- **Why**: Git shows who changed what, and undoes it. The evaluation runs before anything reaches others.
- **Rejected**: live at once, because nothing would make sure that the evaluation ran.

## 8. Code is written after spec 004 is merged

- **Decision**: plan and tasks now. When 004 is in `main`, merge it here, check the plan and tasks again with `/speckit-analyze`,
  then build, evaluate, review and open the pull request. The project owner merges it.
- **Why**: both change `service.py`, `models.py`, `config.py`, the trace and the evaluation.
