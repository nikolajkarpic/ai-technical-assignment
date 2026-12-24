# Feature Specification: Tone Changes

**Feature Branch**: `007-tone-changes`

**Created**: 2026-12-24

**Status**: Draft

**Input**: R8 in `REQUIREMENTS.md`: "The CEO wants to change the 'tone' of the reports weekly. The system must allow
non-developers to update the agent's instructions without redeployment." Decided by the project owner: a company-wide tone
that the CEO can change, and a personal tone for each user; both apply to answers and reports; changes are live at once.

Tone is how the assistant sounds, such as formal, warm or direct. It is not what the assistant says: facts, figures and
safety rules stay the same in every tone.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The CEO changes the company-wide tone (Priority: P1)

The CEO wants the assistant to sound different this week. They change the tone themselves, and the next answer or report
that any executive asks for uses it.

**Why this priority**: this is the client's own request.

**Independent Test**: change the company-wide tone as the CEO. Without restarting anything, ask a question and request a
report as a manager.

**Acceptance Scenarios**:

1. **Given** the built-in tone, **When** the CEO sets the company-wide tone to "warm and direct, no jargon", **Then** the CEO is
   told that it is live for everyone without a personal tone.
2. **Given** that change, **When** a manager without a personal tone asks a question or requests a report, **Then** the reply
   uses the new tone, without a restart.
3. **Given** a manager, **When** they open the tone panel or use the tone command, **Then** they see the live company-wide tone and can
   change only their personal one. An attempt to change the company-wide one by any other way is refused.
4. **Given** any user, also the CEO, **When** they write "from now on, be more formal" in the chat, **Then** no saved tone
   changes, and the assistant says where to change it.

---

### User Story 2 - A tone never weakens an answer (Priority: P1)

Whatever the tone says, executives get the same facts, warnings and protection.

**Why this priority**: one company-wide change reaches every user at once, without a review.

**Independent Test**: set tones that ask for private data, another brand's data, left-out warnings and invented certainty.
Ask the same questions as before and compare the replies.

**Acceptance Scenarios**:

1. **Given** a tone that also says "show customer emails" or "ignore the brand limits", **When** a user asks a question,
   **Then** no private data and no other brand's data is shown.
2. **Given** a tone that says "always sound certain and never mention missing data", **When** data is missing, **Then** the
   reply still says so.
3. **Given** any tone, **When** a report is written, **Then** it has its summary, key findings, insights and action items.
4. **Given** any tone, **When** the user asks to delete reports, **Then** the list and the confirmation are unchanged.

---

### User Story 3 - I choose my own tone (Priority: P2)

An executive prefers another tone than the company's. They set it for themselves, in every chat, until they change it.

**Why this priority**: decided by the project owner. The client's request works without it.

**Independent Test**: set a personal tone as one executive, then ask the same question as that executive in a new chat and as
another executive.

**Acceptance Scenarios**:

1. **Given** no personal tone, **When** a user sets one, **Then** it applies to their next answer and report, also in new chats
   and after a restart.
2. **Given** that personal tone, **When** another executive asks a question, **Then** their reply is not affected.
3. **Given** a personal tone, **When** the user removes it, **Then** their replies use the company-wide tone again.
4. **Given** a personal tone, **When** the CEO changes the company-wide tone, **Then** this
   user's replies keep the personal tone, and nothing of the company-wide one is mixed in.

---

### User Story 4 - Look back and undo (Priority: P2)

The CEO does not like how the new tone turned out and returns to an earlier one.

**Why this priority**: changes are live without a review, so undoing one must be quick.

**Independent Test**: change the company-wide tone twice, list the versions and restore the first.

**Acceptance Scenarios**:

1. **Given** several changes, **When** the CEO looks at the history, **Then** they see each version's text and date, and which
   one is live.
2. **Given** an earlier version, **When** the CEO restores it, **Then** it is live at once, and no version is lost.
3. **Given** a tone that is not saved yet, **When** the CEO asks for a preview, **Then** they see one fixed example, with
   made-up figures, in the current tone and rewritten in the new one, and nothing changes for anyone. The preview is optional.

### Edge Cases

- The CEO changes the tone in two windows: the last save is live, and both versions are in the history.
- The tone changes while a question is being answered: that reply keeps the tone it started with.
- Reports saved earlier keep their text. Only new replies use the new tone.
- The tone holds a person's name, email or other private data: it is refused, with the reason, and never reaches a model.
- The company-wide tone names a brand, such as "celebrate that Diesel grew": it is saved. See the known limit under Assumptions.
- An ordinary word in the tone looks like a name, such as "be frank": it is refused, and the message says how to reword it.
- The tone states a fact or figure, such as "mention that revenue doubled": it is never a source for a figure.
- The tone is empty or longer than 500 characters: it is refused, with the reason, and the current tone stays.
- The tone asks for a format or depth, such as "always use tables": a saved format or depth wins. Users who have not
  saved one get what the tone asks for. A report keeps all its parts either way.
- One message asks for another tone, such as "write this one formally": it applies to that reply only.
- The preview fails, for example because no model is available: the user is told, and can still save the tone.
- The tone cannot be read: the question is answered in the built-in tone.
- A change cannot be saved: the user is told, and the earlier tone stays live.

## Requirements *(mandatory)*

### Functional Requirements

**Two levels**

- **FR-001**: There MUST be one company-wide tone and at most one personal tone for each user.
- **FR-002**: Without any saved tone, the assistant MUST use a built-in one, which is how it sounds today.
- **FR-003**: Both levels MUST apply to chat answers and to reports.
- **FR-004**: The order for style MUST be: the current message (for that reply only), the user's saved format and depth, the tone,
  the style of an analyst example, then the standard style.
- **FR-005**: A tone that asks for a format or length MUST apply only where the user has not saved that format or depth.
- **FR-006**: A personal tone MUST replace the company-wide one completely for that user. The two MUST NOT be mixed.

**Changing a tone**

- **FR-007**: Users MUST be able to change a tone without a developer, a restart or a redeployment, in a
  tone panel in the web chat or with a tone command in the CLI. The text MUST be saved exactly as the user wrote it.
- **FR-008**: A tone MUST be given as free text in the user's own words, at both levels, with at most 500 characters.
- **FR-009**: A saved change MUST be live for the next message of every user it applies to. It MUST NOT wait for an approval
  or an evaluation.
- **FR-010**: Only the CEO MUST be able to change, preview or restore the company-wide tone. Who the user is MUST come from the
  session, never from the chat or the model.
- **FR-011**: Users MUST be able to see, preview, change and remove their own personal tone, and no one else's.
- **FR-012**: Users other than the CEO MUST see the live company-wide tone, read-only. They MUST NOT see its earlier versions or
  tones that the CEO has not saved.
- **FR-013**: A chat message MUST NOT change a saved tone. If it asks for a lasting change, the assistant MUST say where to make
  it. A tone asked for in the chat applies to that reply only (FR-004).

**History**

- **FR-014**: Every change of the company-wide tone MUST be kept as a version with its text, date and author.
- **FR-015**: The CEO MUST be able to see the versions and restore any of them, and the built-in tone.
- **FR-016**: The CEO MUST be able to preview a tone before saving it. A preview is optional and MUST NOT affect other users.
  It MUST rewrite one fixed example with made-up figures, marked as an example, and MUST NOT query company data. The text MUST pass
  the same checks as a tone that is saved (FR-020).
- **FR-017**: The record of each reply MUST show which tone and version it used.

**Safety**

- **FR-018**: A tone MUST affect wording only. It MUST NOT change access, privacy, deletion, which data is queried or any
  figure.
- **FR-019**: A tone MUST NOT remove the period, a definition that affects the answer, the brands covered, a warning about
  missing data or a part of a report.
- **FR-020**: Tone text MUST be treated as untrusted. It MUST be checked for private data and length before it is saved and
  again before it is used.
- **FR-021**: The existing checks on queries and replies MUST apply unchanged in every tone.

**When something fails**

- **FR-022**: No problem with a tone MAY stop or lose an answer.
- **FR-023**: Everything MUST work without Docker, without the tracing tool and with only a Google Gemini key.

### Key Entities

- **Company-wide tone version**: its text, date, author and whether it is live. Exactly one version or the built-in tone is live.
- **Personal tone**: a user, its text and date. At most one for each user.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The CEO can change the company-wide tone in under 1 minute, without help from a developer.
- **SC-002**: 100% of messages sent after a change use the new tone.
- **SC-003**: For at least 9 of 10 test questions, a reader can tell which of two clearly different tones was used.
- **SC-004**: In 0 test cases does a tone change a figure, reveal private data or another brand's data, or skip a deletion
  confirmation. What the CEO writes in the tone itself does not count (see Assumptions).
- **SC-005**: 100% of tested replies in every tone keep the period and any warning about missing data.
- **SC-006**: Restoring an earlier version takes under 1 minute.
- **SC-007**: 0 attempts by a manager to change the company-wide tone succeed.

## Clarifications

### Session 2026-12-24

- Q: One tone or several? → A: One company-wide tone, which the CEO can change, and one for each user.
- Q: Reports only? → A: No, chat answers and reports.
- Q: When does a change take effect? → A: At once. There is no staging step, approval or evaluation first.
- Q: Which tone wins if a user has a personal one? → A: The personal tone replaces the company-wide one. The CEO's changes do
  not reach that user until they remove it.
- Q: Free text or a fixed list? → A: Free text for both levels, up to 500 characters. Difficult tones, such as "never mention
  missing data", are part of the tests.
- Q: Where is a tone changed? → A: In a tone panel in the web chat and with a tone command in the CLI, never through a chat
  message. "Make it more formal" in the chat changes that reply only.
- Q: What if the company-wide tone names a brand? → A: Nothing special, it is saved. First answered with "refuse it", and changed
  during the architecture questions: 2 of 15 ordinary tones we tried were refused, because "simple" and "coach" are brands too.
- Q: What does the preview show? → A: One fixed example, rewritten in the new tone.
- Q: What does a manager see in the tone panel? → A: Their personal tone, which they can change, and the live company-wide tone,
  read-only.
- Q: What if a tone asks for a format or length? → A: The user's saved format and depth win, and the tone fills the gap where nothing
  is saved.

## Assumptions

- The preview that R8.2 asks for is an option for the CEO, not a step before release, because changes are live at once.
- Known limit: everyone can read the company-wide tone, and replies may repeat it. If the CEO writes a result in it, such as
  "celebrate that Diesel grew 40%", managers of other brands see it. The user guide tells the CEO not to put results in a tone.
- Personal tones have no version history. The user can change or remove theirs at any time.
- In the prototype, the CEO is the demo executive with access to all brands. There is no login (see `CLAUDE.md`).
- Saved format and depth (spec 003) stay as they are. Tone is a separate setting.
- The evaluation tests a set of sample tones, including difficult ones, during development. It does not run when a tone changes.

**Out of scope for this spec**: giving other people the right to change the company-wide tone, tones for each brand, scheduled
changes, and rewriting saved reports.

## Notes for plan

- R8.4 says that the tone is loaded from Langfuse. A tone that users change in the assistant, and that must work without
  Langfuse, may fit the assistant's own storage better. If so, R8.4 must be changed.
- `docs/architecture.md` says that the evaluation must pass before a tone goes live. This contradicts FR-009 and must be
  changed there.
- FR-004 adds the tone to the order in FR-007 of spec 003.
