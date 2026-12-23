---
name: speckit-flow-grill
description: Interview the user relentlessly about behavior and edge cases; fold answers into spec.md
compatibility: Requires spec-kit project structure with .specify/ directory
metadata:
  author: financetrackerkarpic
  source: flow:commands/speckit.flow.grill.md
---

# Grill the Spec

Adapted from Matt Pocock's `grill-me` skill. Interview the user relentlessly about the
feature just specified until you both share one understanding of how it must behave.

## User Input

```text
$ARGUMENTS
```

## Scope

- **In scope**: user-visible behavior, edge cases, failure modes, empty/limit states,
  permissions (who can see/do what), data lifecycle (create/edit/delete/undo), concurrency,
  money/rounding/currency, time zones, migrations of existing data, what is explicitly OUT.
- **Out of scope**: architecture, libraries, file layout, schemas. If the user volunteers
  these, don't debate them: append them verbatim under `## Notes for plan` in spec.md
  so `/speckit.flow.grill-arch` picks them up.

## Execution

1. Locate the active feature's `spec.md` (from `.specify/feature.json` or the specify
   output). Read it fully.
2. Build the decision tree: list the open branches (ambiguities, unstated edge cases,
   `[NEEDS CLARIFICATION]` markers). Order them so answers that unblock other questions
   come first.
3. Ask **one question at a time**. Each question:
   - names the concrete scenario ("A user deletes a card that has 40 transactions…"),
   - offers your **recommended answer** and 1–2 alternatives,
   - is answerable in one line.
4. **If the codebase can answer it, read the codebase instead of asking** (existing
   conventions, current behavior, schema constraints). State what you found.
5. After each answer, immediately update spec.md: tighten the affected requirement,
   add acceptance scenarios for the new edge case, and log `Q → A` under
   `## Clarifications` / `### Session <today>`. Follow-up branches the answer opens go
   onto the tree.
6. Stop when every branch is resolved, or the user says "enough"/"done". Do not stop on
   your own after a fixed count — the point is to be relentless — but don't ask questions
   whose answer wouldn't change the spec or tests.
7. Report: questions asked, sections changed, anything deferred to plan.