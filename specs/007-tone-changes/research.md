# Research: Tone Changes

Findings from the code on 2026-12-24. No open questions remain.

## Where the tone goes in the instructions

- **Decision**: a function with `@analyst.instructions`, like `_session` and `_examples`.
- **Rationale**: `prompts/analyst.md` and `definitions.md` form the part that is cached for all users. What the functions return comes
  after it. The value is kept in `Deps` for the whole turn, because Claude rejects its earlier thinking if the instructions change
  between requests.
- **Alternatives**: in the user's message. Rejected, because it would be stored in the history.

## Saved format and depth

- **Decision**: the session section says for each of the two whether it is saved. If not, the tone may set it, then the analyst
  example, then the standard style.
- **Rationale**: today, an unsaved value is shown to the model as "not saved (standard)", which would beat the tone.

## Private data

- **Decision**: mask the tone with a new `Masker`. If the result differs, refuse the tone.
- **Rationale**: saving a masked text would not be what the user wrote. A new masker, as for rating comments, so that a false alarm
  does not hide words in later answers.
- **Tested**: 15 ordinary tones passed. "Write like Warren Buffett", "like Steve Jobs on stage", a full name and an email address were
  refused. Tones that name a famous person are therefore refused too, with a message that says why.
- **False alarms**: 6 of 40 tones written as sentences were refused too, such as "Be frank" and "Sharp and concise. Skip the
  pleasantries.", because an ordinary word looks like a name. The message says so and how to reword it. It does not repeat the word,
  because error messages must not hold names. The check is not relaxed for tones: chat messages use the same one.

## Preview

- **Decision**: one PydanticAI call with the main models, no tools, and the fixed example as input. The current tone and the new one
  are shown side by side. If the current tone is the built-in one, the example is shown as it is, otherwise it is rewritten too.
- **Rationale**: at most two short calls, no query. The answer passes the private-data check before it is shown.
- **Blocked users**: cannot use the preview, because it calls a model. They can still change their tone.
- **Alternatives**: a full turn. Rejected in the spec.

## Web requests

- **Decision**: only GET and POST.
- **Rationale**: the web server forwards no other methods. The routes for ratings work the same way.
