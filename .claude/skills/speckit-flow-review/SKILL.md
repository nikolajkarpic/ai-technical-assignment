---
name: speckit-flow-review
description: Score implementation complexity; run /code-review once, or loop until clean if complex
compatibility: Requires spec-kit project structure with .specify/ directory
metadata:
  author: financetrackerkarpic
  source: flow:commands/speckit.flow.review.md
---

# Review Gate

Runs after `/speckit.implement`. Code review runs at least once; complex changes loop until
the reviewer finds nothing.

## User Input

```text
$ARGUMENTS
```

## 1. Score complexity

Compute from the feature's diff against the base branch (`git diff --stat <base>...HEAD`
plus uncommitted changes) and `tasks.md`. The change is **complex** if ANY holds:

- any task tagged `[tier:opus]`, or any task that escalated during dispatch;
- touches DB migrations, RLS/policies, auth/session, permissions, payments/money math,
  webhooks, or secrets handling;
- more than ~400 changed lines or more than ~10 files;
- adds a new architectural pattern (per `decisions.md`).

Otherwise it is **simple**. State the verdict and which rule triggered it.

## 2. Review

- **Simple**: invoke the `code-review` skill once (Skill tool, args `medium --fix`).
  Fix anything it reports that `--fix` didn't, re-run the relevant tests. Done.
- **Complex**: loop:
  1. invoke `code-review` with args `high --fix`;
  2. run typecheck + the tests covering touched areas; fix failures;
  3. if the review reported zero findings, stop — clean;
  4. otherwise repeat. **Cap at 5 rounds.** If round 5 still reports findings, stop and
     list them for the user instead of looping forever — either the reviewer and the code
     disagree or the issue needs a human decision.
  A finding you judge to be a false positive: say why, and don't count it on the next round.

## 3. Report

Verdict (simple/complex + reason), rounds run, findings fixed per round, anything left open.