# Dispatch: Prompt caching

One wave per task, because they share files. The tasks are a few lines each, so the main session does them without handing them
to other agents. Claude Opus is not used for agents.

- Waves 1 to 4: T001, T002, T003, T004 [tier:sonnet] files: assistant/, evals/__main__.py, tests/
- Wave 5: T005 [tier:sonnet] files: validation.md
- Wave 6: T006 [tier:haiku] files: docs/, evals/README.md

Most expensive if wrong: T004 (something about one user in the shared part), T001 (wrong costs).
