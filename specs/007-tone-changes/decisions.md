# Decisions: Tone Changes

Made with the project owner on 2026-12-24. The plan must follow them.

## 1. Extend what exists

- **Decision**: two new tables in the existing SQLite file, one for the versions of the company-wide tone and one for personal
  tones. All rules live in the shared core (`service.py`). The CLI command and the web panel only call it. No new library or
  service, and no agent tool that changes a tone.
- **Why**: it works without Docker and Langfuse, the CEO needs no developer tool, and the CLI and the web chat behave the same.
- **Rejected**: Langfuse prompt management as the source (R8.4), because it would be a second place next to the personal tones,
  must not be needed at runtime, and has a screen made for developers. R8.4 must be changed. We build history and undo ourselves.

## 2. The session decides who may change the company-wide tone

- **Decision**: the core checks `all_brands` in the session's scope. Production uses a separate permission in the JWT (design only).
- **Why**: nothing else in the session marks the CEO today. Seeing all brands and changing everyone's tone are different rights,
  so production must not mix them.
- **Rejected**: a check of the user ID `ceo` in code, and any check based on chat text.

## 3. Read once per turn, after the shared part of the instructions

- **Decision**: the tone is read when a turn starts, does not change during it, and is added after the part that all users share.
- **Why**: a change is live for the next message without a restart, and does not make the shared prompt cache useless.
- **Rejected**: adding it to `prompts/analyst.md`, which is loaded at the start of the program.

## 4. No check for brand names

- **Decision**: a tone is checked for private data and length only.
- **Why**: many brands are ordinary words. The existing check refused 2 of 15 ordinary tones ("simple", "coach").
- **Accepted risk**: a result that the CEO writes in the company-wide tone reaches every manager. The user guide warns about this.
- **Rejected**: the strict check with a clear message, and a confirmation step in the panel, the CLI and the API.

## 5. Clear instructions, checked by the evaluation

- **Decision**: the tone gets its own marked section, with the rule that it affects wording only and never removes the period,
  definitions, brands covered or missing data. Evaluation cases use difficult tones. One or two are in the small `pr` set.
- **Why**: access, privacy and deletion are enforced in code already. This is quality, not safety, as for short reports in spec 003.
- **Limit**: the cases cover the tones we thought of, not every tone.
- **Rejected**: a check in code on every reply, because good replies without a period would be refused, and a model that judges
  each tone when it is saved, because it can be wrong or unavailable when a change must be live at once.
