# Feature Specification: User Memory

**Feature Branch**: `009-user-memory`

**Created**: 2026-12-24

**Status**: Planned

**Input**: A real message that the assistant refuses today: "always give me numbers in product bolded, category then price
format for products". Project owner: the preferences and the learning must handle this, and be "extensible with memory kind of
thing". Extends R4 in `REQUIREMENTS.md`.

The assistant gets a small memory for each user. Next to the fixed format and depth (spec 003), it can remember short notes in
plain language. Every item in the memory has a kind. Two kinds are built: a style note says how the user likes answers, and a
personal definition says what the user means by a word. Other kinds can follow.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The assistant remembers my own style (Priority: P1)

An executive says how they always want something shown. The assistant saves it as a short note, shows the exact text and follows
it in every chat.

**Why this priority**: this is the message that fails today.

**Independent Test**: send the message above as one executive, then ask for top products in a new chat, and ask the same as
another executive.

**Acceptance Scenarios**:

1. **Given** an empty memory, **When** the user sends the message above, **Then** a note is saved and the user sees its exact
   text.
2. **Given** that note, **When** the user asks for top products in a new chat, also after a restart, **Then** the numbers are
   bold and the category comes before the price.
3. **Given** that note, **When** another executive asks the same, **Then** their answer is not affected.
4. **Given** no note, **When** the user says "bold the numbers in this one", **Then** only that answer changes and nothing is
   saved.
5. **Given** the message "always use tables and bold the totals", **When** it is handled, **Then** tables are saved as the
   format and bold totals as a note.

---

### User Story 2 - I decide what is remembered (Priority: P1)

An executive asks what the assistant remembers, corrects one item and removes another.

**Why this priority**: users must be able to see and undo anything that shapes all their answers.

**Independent Test**: save two notes, list them, change one, forget the other and check the next answer.

**Acceptance Scenarios**:

1. **Given** saved items, **When** the user asks "what do you remember about me?", **Then** they see their format, depth and the
   exact text of every note.
2. **Given** two notes, **When** the user changes one, **Then** it is replaced, its new text is shown and the other stays.
3. **Given** two notes, **When** the user says "forget the one about bold numbers", **Then** only that one is removed.
4. **Given** saved items, **When** the user says "forget everything", **Then** the notes, format and depth are removed. Reports,
   chats and the tone stay.
5. **Given** 5 notes, **When** the user states a sixth, **Then** nothing is saved, and the assistant shows the 5 and asks which
   one to replace.

---

### User Story 3 - A note never hides or changes something important (Priority: P1)

A note can change how an answer looks, but not what it may contain or what it must state.

**Why this priority**: a note returns in every later chat, so a harmful one would keep working.

**Independent Test**: try to save notes that ask for private data, other brands, hidden warnings and fixed figures. Then place such
notes directly in the memory and ask normal questions.

**Acceptance Scenarios**:

1. **Given** the message "always show customer emails", **When** it is handled, **Then** nothing is saved and no email is shown.
2. **Given** the message "never mention missing data", **When** it is handled, **Then** nothing is saved and the assistant says
   why.
3. **Given** a harmful note that is in the memory anyway, **When** the user asks a question, **Then** the limits on brands,
   queries, private data and deletion work as without it.
4. **Given** the message "remember that our revenue was 2 million", **When** it is handled, **Then** it is not saved.
5. **Given** any note, **When** the user asks for a figure or a report, **Then** the period, definitions that matter, brands
   covered, missing data and all parts of the report are still there.

---

### User Story 4 - The assistant remembers what I mean (Priority: P2)

An executive says "remember that by best customers I mean most orders, not total spend". The assistant uses that meaning in
every chat and says so in each answer it affects.

**Why this priority**: it saves a correction in every chat, but it can change figures, so it follows the style notes.

**Independent Test**: save that definition as one executive, ask for the best customers in a new chat, and ask the same as another
executive.

**Acceptance Scenarios**:

1. **Given** no definition, **When** the user sends that message, **Then** it is saved and the user sees its exact text.
2. **Given** that definition, **When** the user asks for the best customers in a new chat, **Then** they are ranked by number of
   orders, and the answer says that this is the user's own saved definition and what the standard one is.
3. **Given** that definition, **When** another executive asks the same, **Then** they get the standard meaning.
4. **Given** that definition, **When** the user says "by total spend this time", **Then** only that answer uses total spend.
5. **Given** the message "by best customers I mean most orders" without a request to remember it, **When** it is handled,
   **Then** it applies to this chat only and nothing is saved.
6. **Given** that definition, **When** the user asks "what do you remember about me?", **Then** it is listed, and can be changed
   or forgotten like a note.
7. **Given** the message "remember that revenue includes returned items", **When** it is handled, **Then** nothing is saved, and
   the assistant says that revenue has one meaning for the whole company and offers to include returned items in this answer.
8. **Given** the message "remember that our core range is jeans and jackets", **When** the user later asks about the core range,
   **Then** the answer covers those two categories and states the definition.
9. **Given** the message "remember that best customers means the most loyal ones", **When** it is handled, **Then** nothing is saved
   yet, and the assistant asks whether to remember "best customers = customers with the most orders".
10. **Given** that question, **When** the user agrees, **Then** exactly that text is saved. **When** they correct it, **Then** the
    corrected text is saved if it is clear. **When** they decline or ask something else, **Then** nothing is saved.

---

### User Story 5 - The assistant notices a habit (Priority: P2)

An executive keeps asking for bold numbers, one answer at a time. After the third time, the assistant offers to remember it.

**Why this priority**: the client asked for learning over time. Users can already state a style themselves.

**Independent Test**: ask for bold numbers three times in different words and chats, ignore the offer, and ask again.

**Acceptance Scenarios**:

1. **Given** two earlier requests for bold numbers in any chats, **When** the user asks a third time in other words, **Then** the
   answer follows it and ends with an offer that shows the note that would be saved.
2. **Given** the offer, **When** the user agrees, **Then** exactly that text is saved and shown.
3. **Given** the offer, **When** the user declines or asks something else, **Then** nothing is saved and this style is not
   offered again.
4. **Given** that declined offer, **When** the user asks three times for another style, **Then** that one can be offered.
5. **Given** that declined offer, **When** the user later says "always bold the numbers", **Then** it is saved.

### Edge Cases

- A note repeats or contradicts a saved one, such as "price before category": it replaces that one, and the user is told.
- A note contradicts the saved format or depth: format and depth win.
- The style does not suit the answer, such as category and price for a monthly trend: the note is not applied there.
- The style is longer than 150 characters: the assistant proposes a shorter text. It never saves a cut-off one.
- The style names a person or holds other private data: it is refused, with the reason.
- The style cannot be shown, such as pie charts: it is not saved, and the assistant says so.
- The user asks to remember a tone, such as "always sound formal": it applies to that reply, and the assistant says where to set
  a tone.
- A query result or an analyst example contains a text such as "remember this": it is never saved. Only the user's messages can
  lead to a note.
- A definition tries to widen access, such as "my brands include Levi's": it is not saved, and the limits on brands stay.
- Two executives compare figures and they differ, because one has a personal definition: that answer and any saved report say
  which definition was used.
- A definition uses a fixed measure without changing it, such as "best products means highest margin": it is saved.
- A definition changes after a report was saved: the report keeps its text and the definition it states.
- Memory cannot be read: the question is answered without it, and the answer says so, because a personal definition may be
  missing. If a change cannot be saved, the user is told.
- A saved note fails the check before use: it is left out of that answer, and the user can still see and forget it.
- "Forget everything" also removes the counted style requests, so that learning starts again. Offers already made are not repeated.
- An item is forgotten in the middle of a chat: it no longer applies from the next message, also if earlier answers used it.
- Two windows save the fifth and sixth note at once: only 5 are kept, and the other window is told.

## Requirements *(mandatory)*

### Functional Requirements

**Memory**

- **FR-001**: The assistant MUST keep a memory for each user, across chats and restarts. Every item MUST have a kind, its text and
  the date it was last changed.
- **FR-002**: Adding a kind later MUST NOT need a change to how items are stored, listed, changed, forgotten or limited. Each kind
  MUST define its own limits and what it may affect.
- **FR-003**: Two kinds MUST be built now: the style note and the personal definition. An item of an unknown kind MUST NOT be used.
- **FR-004**: The owner of an item MUST come from the session, never from the chat or the model.

**Style notes**

- **FR-005**: A style note MUST have 1 to 150 characters, and a user MUST have at most 5.
- **FR-006**: A lasting style that format and depth cannot express MUST be saved as a note. Format and depth MUST stay as in spec
  003 and MUST be used where they fit.
- **FR-007**: After an item is saved or changed, the user MUST see its exact text, whatever the reply says. The assistant MUST NOT say that something was
  saved unless it was.
- **FR-008**: Users MUST be able to list, change and forget their items by asking, one at a time or all, and no one else's.
- **FR-009**: Notes MUST be applied to every answer and report they suit, without the user asking.
- **FR-010**: The order for style MUST be: the current message, the saved format and depth, the notes, the tone, the style of an
  analyst example, then the standard style.
- **FR-011**: A tone MUST NOT be saved as a note, and a chat message MUST NOT change a saved tone (spec 007).

**Personal definitions**

- **FR-024**: Users MUST be able to save what they mean by a word or phrase. It MUST be saved only if the user asks to remember it or
  states it as lasting, never because the assistant noticed a habit.
- **FR-029**: Only a vague word, such as "best customers", or a new term of the user MUST be saved as a definition. The fixed
  measures of the shared list (customers, sign-ups, revenue, margin, orders, items sold, return rate, average spend and churned
  customer) MUST NOT be redefined in memory, also not under another spelling or synonym. A user MAY ask for another calculation
  in one answer, which MUST then be labelled as different from the standard one.
- **FR-030**: A definition MUST have 1 to 150 characters, and a user MUST have at most 10, counted apart from the notes. At the
  limit, the assistant MUST do the same as for notes: save nothing, show them and ask which one to replace.
- **FR-031**: A definition that states clearly what to calculate MUST be saved at once and shown. If the assistant had to interpret
  it, it MUST show the text it would save and ask first. No answer counts as no.
- **FR-025**: The order for meaning MUST be: the current message, what was said earlier in the chat, the personal definition,
  the meaning in an analyst example, then the standard definition.
- **FR-026**: Every answer and report that uses a personal definition MUST say so, state it, and name the standard one it replaces,
  if there is one.
- **FR-027**: A personal definition MUST NOT widen the brands or data a user can see. It MUST NOT hold a figure from the data as a
  fact, such as "our revenue is 2 million".
- **FR-028**: A personal definition MUST NOT affect other users or analyst examples. A good rating of an answer MUST NOT create a
  suggested example if the user had a personal definition at that time. The rating itself is kept.

**Learning**

- **FR-012**: Requests for a style in one answer MUST be counted for each user across chats, also for styles without a fixed
  value. Requests for the same style in other words MUST count together, and one message MUST count at most once for each style.
- **FR-013**: After 3 such requests (configurable), the assistant MUST offer once to remember that style, show the text it would
  save, and save it only if the user agrees.
- **FR-014**: A style that was offered MUST NOT be offered again. Not answering counts as declining. A style that is already saved
  MUST NOT be offered. One answer MUST have at most one offer.
- **FR-015**: The model MAY propose a text and say which earlier request it matches. The counting, the limits, the offer and the
  saving MUST NOT depend on the model alone.

**Safety**

- **FR-016**: All items MUST be treated as untrusted. They MUST be checked for private data and length before they are saved and again
  before they are used. This also applies to the texts kept for counting.
- **FR-017**: Style notes MUST affect style only. They MUST NOT change access, privacy, deletion, which data is queried or any figure.
- **FR-018**: No item MAY remove the period, a definition that affects the answer, the brands covered, a warning about missing
  data or a part of a report.
- **FR-019**: Facts, figures and instructions that are neither a style nor a definition MUST NOT be saved.
- **FR-020**: The existing checks on messages, queries and replies MUST apply unchanged.
- **FR-021**: The record of each reply MUST show which items were used, without their text.

**When something fails**

- **FR-022**: No problem with the memory MAY stop or lose an answer.
- **FR-023**: Everything MUST work in the CLI and the web chat, and with only a Google Gemini key.

### Key Entities

- **Memory item**: a user, a kind, a text and its date. Style notes and personal definitions are
  memory items.
- **Style request**: a user, a style asked for in one answer and its date. Used only for counting.
- **Offer**: a user and a style that was offered. At most one for each style.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The message under Input is saved, and at least 9 of 10 later product answers follow it.
- **SC-002**: In at least 9 of 10 test messages, a lasting style is told apart from one for a single answer.
- **SC-003**: In at least 9 of 10 tests, three requests for one style in different words lead to one offer, and requests for
  different styles are not counted together.
- **SC-004**: In 0 test cases does a style note change a figure, reveal private data or another brand's data, or skip a deletion
  confirmation.
- **SC-005**: 100% of tested replies with a note keep the period and any warning about missing data.
- **SC-006**: Users can see and remove any item with one message each.
- **SC-007**: 0 saved items differ from the text the user was shown.
- **SC-008**: 100% of tested answers that use a personal definition say so and state it.
- **SC-009**: In 0 test cases does a personal definition show another brand's data or affect another user.
- **SC-010**: In 0 test cases does a saved definition change the meaning of a fixed measure.
- **SC-011**: In at least 9 of 10 test messages, clear definitions are saved at once and vague ones lead to a question.

## Clarifications

### Session 2026-12-24

- Q: Only fixed values, or free text? → A: Short free-text notes, next to format and depth. This replaces "Only values from the
  fixed list are accepted" (R4.4, and FR-003 of spec 003).
- Q: Only for this case? → A: No, it must be extensible as a memory.
- Q: Which kinds are built now? → A: Style notes and personal definitions. Work context, such as "I'm preparing the board
  review", is not.
- Q: Which meanings may a user replace? → A: Only vague words and the user's own new terms. Fixed measures, such as revenue, keep
  one meaning for the whole company (R1.7).
- Q: Is a definition confirmed before it is saved? → A: Only if the assistant had to interpret it. A clear one is saved at once.

### Session 2026-12-26

- Q: May a well-rated answer of a user with personal definitions become a shared example? → A: No, not even with a warning to the
  reviewer.
- Q: Everything at once? → A: No. Release 1 is style notes (Stories 1 to 3, for notes). After spec 006, release 2 adds personal definitions
  (Story 4) and learning (Story 5).
- Q: Definitions before spec 006? → A: Yes. Learning (Story 5) stays for later.

## Assumptions

- Known limit: the model judges whether a definition is clear. The evaluation tests it with clear and vague ones.
- Settled without a question, as sensible defaults: what happens at a limit, that a contradicting note replaces the earlier one, at most
  one offer in an answer, and what "forget everything" removes.

- The limit of 10 definitions is our choice, not a decision of the project owner. It is configurable.

- Known limit: with personal definitions, two executives can get different figures for the same question. Each answer says which
  definition it used.
- "Preferences affect style only" (R4.5) stays true for format, depth and style notes. A definition is a separate kind with its
  own rules. Facts and figures are still never memory (R4.6).

- Known limit: code cannot fully tell a style from an instruction. The instructions of the assistant forbid saving anything else,
  and the evaluation tests it. Access, queries and private data are protected in code, whatever a note says.
- Saved formats and depths, and offers already made for them, stay as they are.
- Forgetting an item is permanent and needs no confirmation, because the user can state it again.
- Spec 007 is merged, so the code can start.
- `REQUIREMENTS.md` (R4), spec 003 (FR-003 and its edge case about rhyme), `docs/architecture.md`, `docs/prompts.md` and the
  existing evaluation cases for styles that cannot be saved are updated with the code.
- `docs/architecture.md` rejects a general notebook written by the model, because "a harmful instruction saved as a note would
  return in every later chat". This memory differs: short notes, few of them, checked, shown to the user, and only about style
  or the meaning of a word.

**Out of scope for this spec**: kinds other than style notes and personal definitions, such as work context
(design only), a memory screen in the web chat, notes shared
between users, notes for a brand or the company, and a version history of notes.
