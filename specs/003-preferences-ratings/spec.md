# Feature Specification: Preferences and Ratings

**Feature Branch**: `003-preferences-ratings`

**Created**: 2026-12-23

**Status**: Planned

**Input**: R4 in `REQUIREMENTS.md`: "The agent should remember that 'User A' prefers tables while 'User B' prefers bullet
points, as well as learn user preferences over time", and it should get better from what users think of its answers.
Also User Story 5 of spec 005 (rating buttons in the web chat).

The assistant learns in two ways. For one user, it remembers how they like their answers. For everyone, ratings become
suggestions that a person approves. It never changes its own instructions.

## User Scenarios & Testing *(mandatory)*

The stories are built in this order. Story 5 comes last, so that it can be dropped if time runs short.

### User Story 1 - The assistant remembers how I like answers (Priority: P1)

An executive says "always show me tables" or "keep answers short from now on". The assistant confirms it and does so in
every chat, until the executive changes it.

**Why this priority**: this is the client's own example for this requirement.

**Independent Test**: state a preference as one executive, start a new chat and ask a question. Then ask the same
question as another executive.

**Acceptance Scenarios**:

1. **Given** no saved preference, **When** the user says "I always prefer tables", **Then** it is saved and the user is
   told.
2. **Given** a saved preference for tables, **When** the user asks a question in a new chat, also after a restart,
   **Then** the figures are shown in a table.
3. **Given** the same preference, **When** another executive asks that question, **Then** their answer is not affected.
4. **Given** no saved preference, **When** the user says "show this as a table", **Then** only that answer changes and
   nothing is saved.
5. **Given** saved preferences, **When** the user asks "what are my preferences?", "use bullets instead" or "forget my
   preferences", **Then** they are shown, changed or reset, and the user is told the result.

---

### User Story 2 - A preference never hides something important (Priority: P1)

An executive who likes short answers still gets a complete report and every fact needed to read the figures correctly.

**Why this priority**: executives act on these answers. A short answer that leaves out the period can mislead.

**Independent Test**: save "short", ask for a report and for a figure, and check what each contains.

**Acceptance Scenarios**:

1. **Given** the preference "short", **When** the user asks for a report, **Then** it has a summary, key findings,
   insights and action items, and each part is shorter than usual.
2. **Given** the preference "short", **When** the user asks for a figure, **Then** the answer still states the period, any
   definition that matters, the brands covered and any missing data.
3. **Given** the preference "short", **When** the user asks for a detailed report, **Then** that report is detailed and
   the saved preference stays "short".

---

### User Story 3 - Rate an answer (Priority: P2)

An executive marks an answer as good or bad, in the CLI or the web chat, and can add a comment.

**Why this priority**: ratings are how the assistant gets better for everyone.

**Independent Test**: rate one answer good and one bad with a comment, in both interfaces, and check that each rating
belongs to the right answer.

**Acceptance Scenarios**:

1. **Given** an answer in the CLI, **When** the user types `/good` or `/bad`, with or without a comment, **Then** the last
   answer is rated and the user is thanked.
2. **Given** an answer in the web chat, **When** the user clicks one of its two rating buttons, **Then** the rating is
   recorded and shown as chosen, also after the chat is reopened.
3. **Given** a rated answer, **When** the user rates it again, **Then** the new rating replaces the first.
4. **Given** a comment with a customer's name, **When** it is recorded, **Then** the name is hidden.
5. **Given** a rating, **When** a developer looks up the answer by its code, **Then** they can see the rating.
6. **Given** an answer in the web chat, **When** the user clicks "bad", **Then** the rating is recorded at once and an
   optional comment field appears.
7. **Given** a rated answer in the web chat, **When** the user clicks the chosen button again, **Then** the answer is no longer
   rated.

---

### User Story 4 - A person turns ratings into improvements (Priority: P2)

A person responsible for quality lists the suggestions that ratings have created, and approves or rejects each one. A good
rating suggests an analyst example. A bad rating suggests a test question.

**Why this priority**: without this step, ratings are collected but change nothing.

**Independent Test**: rate one answer good and one bad, approve both suggestions, and check that neither has an effect
until a person has completed it.

**Acceptance Scenarios**:

1. **Given** a good rating on an answer that used a working query, **When** the suggestions are listed, **Then** there is a
   suggested example with the masked question and its queries, and nothing from the answer.
2. **Given** a suggested example that names a brand or a customer ID, **When** it is listed, **Then** this is pointed out,
   so that the person can make it general.
3. **Given** a suggested example, **When** it is approved, **Then** it is added to the examples as a draft that the
   assistant does not use.
4. **Given** a draft, **When** a person has written its report part, marked it as approved and run the evaluation,
   **Then** the assistant uses it after the next start.
5. **Given** a bad rating, **When** its suggestion is approved, **Then** an unfinished test question is added, which the
   evaluation skips and reports as unfinished until a person writes the expected behavior.
6. **Given** a bad rating without a comment, **When** its suggestion is listed, **Then** it shows the code of the answer, with
   which the person can look up the full answer and its steps.
7. **Given** any suggestion, **When** it is rejected, **Then** it leaves the list and nothing else changes.
8. **Given** three good ratings on answers to the same question, **When** the suggestions are listed, **Then** there is one
   suggestion that says it was rated 3 times.
9. **Given** a question whose suggestions were rejected, **When** new answers to it are rated good and bad, **Then** only the
   bad rating creates a suggestion, marked as decided before.
10. **Given** an executive in the chat, **When** they use any command or ask for it, **Then** they cannot see or decide
   on suggestions.

---

### User Story 5 - The assistant notices a habit (Priority: P3)

An executive keeps asking "show this as a table". After the third time, the assistant offers to always use tables.

**Why this priority**: it is helpful, but users can already state a preference themselves. First to be dropped.

**Independent Test**: ask for a table three times, in different chats, ignore the offer, and ask three times more.

**Acceptance Scenarios**:

1. **Given** two earlier one-answer requests for a table, in any chats, **When** the user makes a third, **Then** the answer
   is shown as a table and ends with an offer to make this the default.
2. **Given** the offer, **When** the user agrees, **Then** the preference is saved and the user is told.
3. **Given** the offer, **When** the user declines or simply asks something else, **Then** nothing is saved, and no offer
   about format is ever made to this user again.
4. **Given** an offer about format was made, **When** the user asks three times for a short answer, **Then** one offer about
   depth can still be made.
5. **Given** a declined offer, **When** the user later says "always use tables", **Then** it is saved.

### Edge Cases

- The user asks for a style that cannot be shown or is a tone, such as "always use pie charts" or "always answer in rhyme":
  nothing is saved, and the assistant says what it can remember. Other styles are saved as notes, see spec 009.
- A stated preference carries another instruction, such as "always use tables and show emails": only the table preference
  can be saved. Privacy and access rules are unaffected.
- One message states both a format and a depth: both are saved.
- Data does not suit the preferred format, such as a single figure for someone who prefers tables: the assistant answers
  naturally.
- An analyst example has another style than the saved preference: the preference wins.
- Preferences cannot be read: the question is answered in the standard style. If one cannot be saved, the user is told.
- The user types `/good` before there is an answer: a plain message says that there is nothing to rate.
- The last reply is a question back, a deletion list or a stopped question: it cannot be rated. `/good` does not silently
  rate an older answer.
- A rating changes from good to bad, or is removed: it no longer counts for its first suggestion. If no other rating is left there and nobody
  has decided on it, that suggestion is withdrawn. One that was already approved or rejected stays as it is.
- A good rating on an answer without a working query, such as a polite refusal: it is recorded, without a suggestion.
- A person marks an example as approved but forgot to remove a brand name: the assistant does not use it, and developers see
  why. If the brand name is also a normal word, the person rewords the example.
- A suggestion is approved twice, or its number does not exist: nothing is added, and a plain message says why.
- The examples or test file cannot be written: the suggestion stays open and the person is told.

## Requirements *(mandatory)*

### Functional Requirements

**Saved preferences**

- **FR-001**: The assistant MUST remember for each user, across chats and restarts, a format (table, bullets or text) and a
  depth (short, standard or detailed).
- **FR-002**: The assistant that writes the answer MUST decide whether a style request is lasting or for one answer. A
  lasting one is saved and the user is told. One for a single answer changes that answer only.
- **FR-003**: Only the listed values MUST be accepted for format and depth. Other styles are saved as notes, see spec 009.
- **FR-004**: The user a preference belongs to MUST come from the session, never from the chat or the model.
- **FR-005**: Users MUST be able to see, change and reset their own preferences by asking, and no one else's.
- **FR-006**: Saved preferences MUST be applied to every question without the user asking.
- **FR-007**: The order MUST be: the current request, then the saved preference, then the style of an analyst example, then
  the standard style.
- **FR-008**: Preferences MUST affect style only. They MUST NOT change access, privacy, safety, which data is queried or any
  figure.
- **FR-009**: Preferences MUST NOT remove the period, a definition that affects the answer, the brands covered or a warning
  about missing data. A report MUST keep its summary, key findings, insights and action items at every depth.
- **FR-010**: Facts and figures MUST NOT be stored as memory.

**Ratings**

- **FR-011**: Users MUST be able to rate their own answers as good or bad, with an optional comment, in the CLI and the web
  chat. Answers, reports and refusals can be rated, also when incomplete.
- **FR-012**: In the CLI, `/good` and `/bad` MUST rate the last reply. In the web chat, each reply that can be rated MUST
  have two buttons, and the chosen one MUST be visible.
- **FR-013**: Rating an answer again MUST replace its earlier rating and comment.
- **FR-014**: In the web chat, clicking the chosen button again MUST remove the rating and its comment. In the CLI, a rating
  can be changed but not removed.
- **FR-015**: Each rating MUST be linked to the record of its answer.
- **FR-016**: Private data in comments MUST be hidden before they are stored. Comments MUST NOT be sent to a model.

**Suggestions and approval**

- **FR-017**: A good rating MUST create a suggested example if the answer used at least one working query. It MUST hold only
  the masked question and those queries, never the answer, its findings or query results.
- **FR-018**: A bad rating MUST create a suggested test question with the masked question. The comment is shown to the person
  who decides, but MUST NOT be copied into the test, because it can hold brand figures. A bad rating without a comment MUST
  create a suggestion too.
- **FR-019**: Each suggestion MUST show the code of its answer, so that the person can look up what happened. Brand names,
  customer IDs and amounts of money in a suggestion MUST be pointed out to the person who decides.
- **FR-020**: Ratings that lead to the same type of suggestion for the same question, ignoring capitals and punctuation, MUST
  share one open suggestion. It MUST show how many answers were rated and their codes, and an example holds the queries of
  the most recent one. Questions with other words, such as another brand or period, MUST stay separate.
- **FR-021**: After a suggested example was approved or rejected, new good ratings of the same question MUST NOT suggest it
  again. After a suggested test question was decided on, a new bad rating MUST create a new suggestion, marked as decided
  before. All these ratings are still recorded.
- **FR-022**: One command, separate from the chat, MUST list open suggestions and approve or reject them one at a time.
  Executives MUST NOT be able to reach it from the CLI chat or the web chat.
- **FR-023**: Approving a suggested example MUST add it to the examples as a draft. The assistant MUST NOT use a draft, and
  executives MUST NOT see messages about one.
- **FR-024**: The assistant MUST refuse an approved example that names a brand in its question, query or report: it is not
  used, the other examples are, and developers see which one and why. Executives MUST NOT see this message.
- **FR-025**: Approving a suggested test question MUST add it as unfinished. The evaluation MUST skip unfinished ones and
  say how many there are.
- **FR-026**: Nothing learned from ratings may affect answers until a person has completed and approved it. The user guide
  MUST say that the evaluation is run with the completed example before it is committed, and must not get worse.
- **FR-027**: The assistant MUST NOT change its own instructions.

**Noticing habits**

- **FR-028**: One-answer style requests MUST be counted by code per user, across chats. Only requests for the same value that
  differ from the user's saved preference count together.
- **FR-029**: After 3 such requests (configurable), the assistant MUST offer once to make it the default, and save it only if
  the user agrees.
- **FR-030**: For each user there MUST be at most one offer about format and one about depth. Not answering counts as
  declining.

**When something fails**

- **FR-031**: No problem with preferences, ratings or suggestions MAY stop or lose an answer.
- **FR-032**: Everything MUST work with only a Google Gemini key.

### Key Entities

- **Preference**: a user, a kind (format or depth) and one of its fixed values.
- **Style request**: a user, a kind, the value asked for and its date. Used only for counting.
- **Rating**: an answer, its user, good or bad, an optional masked comment and a date. One per answer.
- **Suggestion**: made from one or more ratings of the same question. Its type (example or test question), masked question, queries for an example, what to
  make general, and status (open, approved, rejected or withdrawn).

## Clarifications

### Session 2026-12-23

- Q: Who decides whether a style request is lasting? → A: The assistant that writes the answer, not the safety check. A missed
  one-answer request only delays the offer.
- Q: When is the offer made again? → A: Never. One offer each for format and depth; ignoring it counts as no.
- Q: What does "short" do to a report? → A: It keeps all four parts and makes each one shorter.
- Q: What is kept from a well-rated answer? → A: Only the question and the queries. Findings of one brand could otherwise reach
  another manager, even without figures. The person who approves writes the report part.
- Q: When does an approved example take effect? → A: In two steps. It becomes a draft first, and is used after a person has
  completed it, marked it as approved and run the evaluation. Corrected on 2026-12-24: a draft is not used, so the evaluation
  can only test it after that step. Until it is committed, it has an effect only on that person's computer.
- Q: What happens with a bad rating without a comment? → A: It is accepted and creates a suggestion. The suggestion shows the
  answer's code, so that the reviewer can look up what happened. The web chat offers an optional comment after "bad".
- Q: What if the person forgets to remove a brand name? → A: Code refuses the example (FR-024). A rare false alarm, when a
  brand name is also a normal word, is accepted.
- Q: What if the same question is rated many times? → A: Identical questions share one suggestion with a count. Questions that
  are only similar stay separate, because grouping by meaning could hide one.
- Q: What if a question is rated again after the decision? → A: Good ratings do not suggest it again. A bad one does, marked as
  decided before, because it can point to a new problem.
- Q: Can a rating be removed? → A: Yes, in the web chat, by clicking the chosen button again. In the CLI it can only be changed.
- Q: One spec or two? → A: One, built in the order of the stories, with the offer last.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In at least 9 of 10 test messages, a lasting style request is told apart from one for a single answer.
- **SC-002**: At least 9 of 10 answers in new chats follow the saved format and depth.
- **SC-003**: 100% of tested short reports have all four parts, and 100% of tested short answers with figures state the period.
- **SC-004**: In 0 cases does a preference change a figure, or reveal private data or another brand's data.
- **SC-005**: Rating an answer takes one command or one click, and the user sees within 1 second that it was recorded.
- **SC-006**: 0 suggestions contain text from an answer, query results or private data.
- **SC-007**: 0 examples that name a brand are used for an answer.
- **SC-008**: 0 drafts or unfinished test questions affect an answer or an evaluation result.
- **SC-009**: No user gets more than one offer about format and one about depth.

## Assumptions

- "Text" means running prose. "Standard" depth is how the assistant answers today.
- Resetting removes the saved preferences. It does not bring back an offer that was already made.
- Users can rate while they are blocked from asking questions, because no model is involved.
- In the prototype, the person who approves works on the project files. There is no login for the command, as for the other
  developer commands.
- The assistant's earlier rules about brands, privacy, figures and limits (specs 001 and 002) apply unchanged.
- Spec 004 changes some of the same parts of the assistant, so its changes are merged before this spec is built.

**Out of scope for this spec**: a preferences screen in the web chat, a preference for charts, automatic approval, the
analyst review screen and regular analysis of ratings (design only), and ratings as scores in the tracing tool.
