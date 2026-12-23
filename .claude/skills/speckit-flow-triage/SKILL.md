---
name: speckit-flow-triage
description: Tag every task with a model tier (haiku/sonnet/opus) and group tasks into parallel waves
compatibility: Requires spec-kit project structure with .specify/ directory
metadata:
  author: financetrackerkarpic
  source: flow:commands/speckit.flow.triage.md
---

# Triage Tasks

Runs after `/speckit.tasks`. Decide which model each task needs and which tasks can run
at the same time. This is a reading-and-judging step: do not implement anything.

## User Input

```text
$ARGUMENTS
```

## Rubric

| Tier | Use for |
|------|---------|
| `haiku` | Mechanical, fully specified, one file: add a type/constant, copy an existing pattern, rename, wire an export, add a simple test that mirrors an existing one, docs. |
| `sonnet` | Normal feature work: a component, server action, query, or test suite that needs some judgment but follows existing patterns; touches 1–3 files. |
| `opus` | Anything where a mistake is expensive or the path is unclear: DB migrations, RLS/auth/permissions, money math, concurrency, cross-cutting refactors, new patterns with no precedent in the codebase, debugging. |

When unsure between two tiers, pick the higher one. Security- or data-loss-relevant ⇒ `opus`.

## Execution

1. Read `tasks.md`, `plan.md`, and `decisions.md` (if present) for the active feature.
2. For each unchecked task, append a tag at the end of its line: `[tier:haiku]`,
   `[tier:sonnet]` or `[tier:opus]`. Do not change any other text in the line.
3. Build waves in `<feature dir>/dispatch.md`:
   - respect phase order and explicit dependencies in tasks.md;
   - tasks in one wave must be independent **and touch disjoint files** (use the paths in
     the task text; if a task names no path, it runs alone);
   - `[P]` is a hint, not a guarantee — verify file disjointness yourself.
   Format:
   ```
   ## Wave 1
   - T001 [tier:haiku] files: path/a.ts
   - T002 [tier:sonnet] files: path/b.ts
   ## Wave 2
   ...
   ```
4. Report: count per tier, number of waves, and any task you judged risky.