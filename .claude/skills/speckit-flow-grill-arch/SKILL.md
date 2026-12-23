---
name: speckit-flow-grill-arch
description: Interview the user about the architecture they have in mind; write decisions.md for the plan
compatibility: Requires spec-kit project structure with .specify/ directory
metadata:
  author: financetrackerkarpic
  source: flow:commands/speckit.flow.grill-arch.md
---

# Grill the Architecture

Runs before `/speckit.plan`. Same method as `/speckit.flow.grill` (adapted from Matt Pocock's
`grill-me`), but about **how** to build it. Goal: the plan reflects the architecture the user
actually wants, and every choice has a stated reason.

## User Input

```text
$ARGUMENTS
```

## Execution

1. Read the feature's `spec.md` (including `## Notes for plan`), `.specify/memory/constitution.md`,
   and skim the code the feature will touch (existing modules, data layer, auth, similar
   features). Ground every question in what is actually there.
2. Start with: "What architecture did you have in mind?" — take whatever the user gives,
   even a sentence, then branch from it.
3. Walk the design tree **one question at a time**, each with your recommended answer and
   the trade-off. Cover, where relevant:
   - where the logic lives (server action / API route / DB function / client),
   - data model and migrations (new tables vs columns, RLS/policies, backfill),
   - reuse: which existing helpers/components/patterns to extend instead of re-creating,
   - failure handling, idempotency, consistency across concurrent writes,
   - performance limits (row counts, pagination, N+1), caching,
   - security boundaries (who is trusted, validation at the edge),
   - testing strategy, rollout (flags, migration order), what NOT to build (YAGNI).
4. If the user's idea conflicts with the codebase or constitution, say so with evidence
   and let them decide.
5. Write the result to `<feature dir>/decisions.md`: one entry per decision —
   `Decision`, `Why`, `Rejected alternatives`. `/speckit.plan` must treat these as
   constraints; a plan that contradicts one must flag it.
6. Stop when the tree is resolved or the user says "enough". Report the decisions.