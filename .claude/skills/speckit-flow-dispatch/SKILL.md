---
name: speckit-flow-dispatch
description: Run triaged tasks wave by wave on subagents sized to each task's tier
compatibility: Requires spec-kit project structure with .specify/ directory
metadata:
  author: financetrackerkarpic
  source: flow:commands/speckit.flow.dispatch.md
---

# Dispatch Tasks to Subagents

Runs before `/speckit.implement`'s own execution. You are the orchestrator: you do **not**
write feature code yourself here — you hand each task to a subagent and verify results.
`/speckit.implement` then continues with whatever is still unchecked.

## User Input

```text
$ARGUMENTS
```

## Execution

1. Read `<feature dir>/dispatch.md`. If it is missing, run `/speckit.flow.triage` first.
2. For each wave, in order:
   - Launch **all tasks of the wave in a single message** with the Agent tool, one agent per
     task, `model` set to the task's tier (`haiku` | `sonnet` | `opus`).
   - Give each agent a self-contained prompt: the task line, the relevant excerpts of
     `spec.md` / `plan.md` / `decisions.md` (not whole files), the exact files it may touch,
     the repo conventions it must follow, and the check to run when done (typecheck/test
     command for that area). Tell it: do not edit files outside its list, do not commit,
     return a short summary of what changed and the check output.
   - Wait for the wave. For each result: run the stated check yourself (cheap — typecheck or
     the single test file). Pass ⇒ mark the task `[X]` in tasks.md. Fail ⇒ retry once with
     the next tier up (`haiku`→`sonnet`→`opus`) and the failure output in the prompt.
     Still failing on `opus` ⇒ leave it unchecked and note why.
   - Do not start the next wave until the current one is green or its failures are logged.
3. Keep your own context small: keep agent summaries, not file dumps.
4. Report per wave: tasks done, escalations, tasks left for `/speckit.implement`.