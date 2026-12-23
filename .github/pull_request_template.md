<!-- Title: type: short summary, for example "feat: add the command line chat". Types: feat, fix, docs, test, chore. -->

## What

<!-- What changes, in one to three sentences or a short list. -->

## Why

<!-- The need or problem. Name the spec and requirement numbers, for example spec 001, R3. -->

## How it was tested

<!-- Commands and results. Say which checks used real models, and which were not run. -->

- [ ] `pytest`
- [ ] `python -m evals pr` with real models, if prompts, models or tools changed

## Risks and limits

<!-- What a reviewer should look at closely, and what is known not to work. "None" is an answer. -->

## Checklist

- [ ] Every problem found has a test or a case in `evals/cases/`
- [ ] No private data, keys or project IDs in code, tests or logs
- [ ] Docs and the status in `docs/build-plan.md` are up to date
