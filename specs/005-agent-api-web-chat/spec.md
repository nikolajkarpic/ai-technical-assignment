# Feature Specification: Agent API and Web Chat

**Feature Branch**: `005-agent-api-web-chat`

**Created**: 2026-12-23

**Status**: Draft

**Input**: User description: "Spec 005 Agent API and web chat (R9 in REQUIREMENTS.md, plus the stop endpoint from spec 001's notes for plan)."

**Related**: `REQUIREMENTS.md` (R9, and R2, R3, R4.8, R5, R7.7, R11 as they appear in the web chat),
`docs/architecture.md`, `docs/build-plan.md`, `specs/001-cli-assistant/spec.md`

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ask questions in the browser (Priority: P1)

An executive opens the web chat, picks who they are from the demo executives and asks questions in plain
language. They see progress while the assistant works, then the complete answer with readable tables.
They can stop a question that takes too long.

**Why this priority**: this is the web chat. Without it, the other stories have no place to live.

**Independent Test**: open the web chat as each demo executive, ask a question, a follow-up and a report
request, and stop a running question.

**Acceptance Scenarios**:

1. **Given** the Diesel manager is chosen, **When** they ask for last month's revenue, **Then** they see
   progress steps in plain language, followed by the whole answer at once, for Diesel only.
2. **Given** an answer, **When** the user asks a follow-up, **Then** it is understood in the context of
   the chat.
3. **Given** an answer with a table, **When** it is shown, **Then** it appears as a table, not as raw text.
4. **Given** the assistant asks what the user means and offers choices, **When** the user clicks a choice,
   **Then** it is sent as their reply. They can also type another reply.
5. **Given** a running question, **When** the user presses Stop, **Then** they see "Stopped", no partial
   answer is shown, and they can ask the next question.
6. **Given** a question that fails, **When** the message is shown, **Then** it says in plain language what
   happened and what to try next, with a short code.
7. **Given** a question that has been running for 20 seconds, **When** the user reloads the page and opens
   that chat, **Then** they see its progress, can still press Stop, and get the answer when it is ready.
8. **Given** a question that was running when the page was closed, **When** the user returns after it has
   finished, **Then** the question and its answer are in the chat.
9. **Given** a question running in chat A, **When** the same executive opens chat B or a new chat, **Then**
   they can read it but not send a message. The page says which chat is busy and lets them go there or stop
   the question.
10. **Given** a question of the CEO is running, **When** the person switches to the Diesel manager, **Then**
    the Diesel manager can ask at once, sees nothing of the CEO's question, and that question keeps running.
11. **Given** the message "What did John Smith buy?", **When** it has been masked, **Then** the user's own
    message changes to "What did [NAME_1] buy?" with a short note that private data was hidden, and it looks
    the same after a reload.

---

### User Story 2 - Each executive sees only their own data (Priority: P1)

The person can switch between demo executives. Each one sees only their own brands, chats and reports,
and nobody can get another executive's access by changing what the browser sends.

**Why this priority**: the web chat opens a new way into the assistant. It must not open a way around the
access rules.

**Independent Test**: switch executives and check that nothing carries over. Then send requests with no
identity, a changed identity, an expired identity and the number of someone else's chat or report.

**Acceptance Scenarios**:

1. **Given** an open chat as the CEO, **When** the person switches to the Diesel manager, **Then** a new
   chat starts and only the Diesel manager's chats and reports are listed.
2. **Given** a request without a valid proof of identity, or with one that was changed or has expired,
   **When** it reaches the assistant, **Then** it is refused and no data is returned.
3. **Given** the Diesel manager, **When** they request a chat or report of another executive by its number,
   **Then** they get the same "not found" as for a number that does not exist.
4. **Given** the Diesel manager, **When** they try to stop another executive's running question, **Then**
   nothing is stopped.
5. **Given** a message that claims to be from the CEO, **When** the Diesel manager sends it, **Then** their
   access does not change.
6. **Given** a user who was blocked in the CLI, **When** they send a message in the web chat, **Then** they
   see the reason and the end time, and can still read their chats and reports.
7. **Given** a first visit, **When** the page opens, **Then** the person chooses an executive and sees each
   one's brands. No executive is chosen in advance.
8. **Given** the Diesel manager in an open chat, **When** the page is reloaded, **Then** the same executive and
   chat are shown. A new tab asks again.

---

### User Story 3 - Delete reports with a clear confirmation (Priority: P1)

An executive asks in the chat to delete reports, sees the matching list, and confirms or cancels with
buttons.

**Why this priority**: deletion is permanent, and the client requires oversight for it.

**Independent Test**: request deletion of 2 and of 11 reports, and confirm, cancel, ignore and reload.

**Acceptance Scenarios**:

1. **Given** 2 matching reports, **When** the user asks to delete them, **Then** both titles are shown with
   a note that deletion is permanent and the buttons Confirm and Cancel. Nothing is deleted yet.
2. **Given** that list, **When** the user presses Confirm, **Then** exactly those reports are deleted and
   disappear from the sidebar.
3. **Given** that list, **When** the user presses Cancel, **Then** nothing is deleted.
4. **Given** more than 10 matches, **When** the list is shown, **Then** Confirm works only after the user
   types the number of reports.
5. **Given** a waiting list, **When** the user types a message instead, **Then** the deletion is cancelled
   and the message is handled as a new one.
6. **Given** a waiting list, **When** the user reloads the page, opens another chat or switches executive,
   **Then** nothing is deleted, the chat says that the request was cancelled, and the old buttons no longer
   work.
7. **Given** a deletion request that was still being worked on when the page was closed, **When** the user
   returns after the list became ready, **Then** it is already cancelled and nothing is deleted.

---

### User Story 4 - Return to earlier chats and reports (Priority: P2)

The sidebar lists the executive's past chats and saved reports. They open a chat and continue it, or read
a report.

**Why this priority**: useful for real work, but the chat is valuable without it.

**Independent Test**: create a chat and a report in the CLI and in the web chat, and open both in the web
chat after a restart.

**Acceptance Scenarios**:

1. **Given** earlier chats, **When** the user opens one, **Then** its messages are shown and a follow-up
   question works.
2. **Given** a chat started in the CLI, **When** the same executive opens the web chat, **Then** the chat is
   listed and can be continued.
3. **Given** a saved report, **When** the user opens it, **Then** it appears beside the chat with its title,
   date and formatted text, whether it is incomplete, and a Copy button. The chat stays usable, and a waiting
   deletion list stays valid.
4. **Given** the assistant saves a report, **When** the answer appears, **Then** the user is told and the
   report is in the sidebar without a reload.
5. **Given** a new executive without chats or reports, **When** they open the web chat, **Then** the sidebar
   says so and the chat suggests example questions.

---

### User Story 5 - Rate answers (Priority: P3)

An executive marks an answer as good or bad and can add a comment.

**Why this priority**: it depends on spec 003, which decides what happens with a rating. Built only once
spec 003 is available.

**Independent Test**: rate one answer good and one bad with a comment, and check that both ratings are
recorded with the right answers.

**Acceptance Scenarios**:

1. **Given** an answer, **When** the user marks it good or bad, **Then** the rating is recorded for that
   answer and shown as chosen.
2. **Given** a rating, **When** the user adds a comment, **Then** it is recorded with private data hidden.
3. **Given** that ratings are not available yet, **When** an answer is shown, **Then** no rating buttons
   appear.

### Edge Cases

- The page is closed while a question runs and nobody returns: the question still finishes within its normal
  limits and is stored.
- The same executive is open in two tabs, in the same chat or in different ones: only one question runs at
  a time. The second tab is told that the assistant is still working, and in which chat.
- The same executive uses the CLI and the web chat at once: each can run one question. The limit of one
  counts within the web chat only.
- Stop is pressed just as the answer arrives: the user sees either the answer or "Stopped", never both.
- Confirm is pressed twice: the reports are deleted once, and the second press changes nothing.
- The assistant itself is restarted while a question runs: that question is lost. The user is told and can ask
  again, and nothing half-finished is stored.
- The connection to the assistant is lost: the user sees a plain message and can try again. The question
  is not sent twice automatically.
- The proof of identity expires during a chat: it is renewed without the user losing the chat.
- An answer or report title contains web code or a link: it is shown as text and never executed.
- An empty message or one longer than 2,000 characters: the user is told before it is sent, and the
  assistant applies the same limit.
- No AI key is set, or the sales data cannot be reached: the web chat still opens, explains the problem,
  and chats and reports can still be read.

## Clarifications

### Session 2026-12-23

- Q: What happens to a running question when the page is reloaded or closed? → A: It keeps running and is
  stored. On return, the user sees its progress or the finished answer, and can still stop it.
- Q: Can an executive ask in a second chat while a question runs in the first? → A: No. One question per
  executive at a time. Reading other chats and reports still works.
- Q: What happens to a waiting deletion list after a reload? → A: It is cancelled, and the chat says so. The
  user asks again.
- Q: Does the user see their own message as typed or masked? → A: Masked, as soon as masking is done, with a
  short note. It looks the same after a reload.
- Q: How does a saved report open? → A: In a panel beside the chat, read only, with a Copy button. No
  download.
- Q: Who is chosen on the first visit and after a reload? → A: The person chooses first. A reload keeps the
  executive and chat, and a new tab asks again.
- From the existing code: chats without messages are not listed, so opening the page or switching executive adds
  nothing to the sidebar.

## Requirements *(mandatory)*

### Functional Requirements

**One assistant, two ways in**

- **FR-001**: The web chat and the CLI MUST use the same assistant, so that every safety, deletion,
  resilience and recording rule of spec 001 applies to both. The web chat MUST NOT contain safety rules of
  its own.
- **FR-002**: The CLI MUST keep working without the web chat.
- **FR-003**: Chats, reports, blocks and limits MUST be shared between the CLI and the web chat.

**Identity and access**

- **FR-004**: On the first visit and in a new tab, the person MUST choose a demo executive before anything else
  is shown. Each choice lists its brands, and none is preselected. A menu at the top MUST allow switching. The
  page MUST say that this is a demo choice and not a login. A reload MUST return to the same executive and chat.
- **FR-005**: Every request to the assistant MUST carry a signed proof of identity with the executive's
  brands. The assistant MUST verify it and refuse requests where it is missing, changed or expired.
- **FR-006**: Access MUST come only from the verified proof, never from the message or other request
  content.
- **FR-007**: The secret used for signing MUST never reach the browser, the repository or the records.
- **FR-008**: Switching executive MUST start a new chat and remove everything of the previous executive
  from the screen.
- **FR-009**: Users MUST only be able to list, open, continue, stop, confirm or rate what is their own.
  Someone else's item MUST look the same as one that does not exist.

**Chat**

- **FR-010**: The web chat MUST have one screen: the chat, a sidebar with past chats and saved reports, and
  the executive menu.
- **FR-011**: While the assistant works, users MUST see progress steps in plain language. The answer MUST
  appear as a whole, after all checks, never word by word.
- **FR-012**: Answers and reports MUST be shown formatted, with readable tables. Content from the assistant
  MUST NOT be able to run code or load anything from other sites.
- **FR-013**: Answers, reports, questions with choices, declined requests, partial answers and failures
  MUST be recognizable as such. Partial answers MUST show what is missing.
- **FR-014**: Failures MUST be shown in plain language with the short code. Internal details MUST NOT be
  shown.
- **FR-015**: Users MUST be able to stop their running question with a button. The assistant MUST offer this
  as its own operation. After a stop, no further AI calls or queries start and no partial answer is shown.
- **FR-016**: In the web chat, only one question MUST run at a time per executive, across all their chats and
  tabs. Until it finishes or is stopped, they MUST still be able to read chats and reports, and MUST see which
  chat is busy. Other executives are not affected.
- **FR-017**: A question MUST keep running and be stored when the page is reloaded or closed, unless the user
  stopped it. A user who returns to the chat while it runs MUST see its progress and be able to stop it.

- **FR-027**: The user's own message MUST be shown as it is stored, with private data replaced, as soon as it
  has been masked. When something was replaced, a short note MUST say so. If masking fails, the message is not
  stored and the user gets the usual failure message.

**Deletion**

- **FR-018**: A deletion request MUST show the number and titles of all matching reports, say that deletion
  is permanent, and offer Confirm and Cancel. For more than 10 reports, the user MUST type the number.
- **FR-019**: The assistant, not the page, MUST decide whether a confirmation is valid. Only the reports
  shown may be deleted.
- **FR-020**: Reloading, opening another chat, switching executive or sending a new message MUST cancel a
  waiting deletion, and so MUST a list that becomes ready while no page is showing the chat. The chat MUST say
  that the request was cancelled. A waiting deletion MUST never be offered again.
- **FR-021**: Reports MUST only be deletable through this confirmed request in the chat. The sidebar MUST
  NOT offer another way.

**History and reports**

- **FR-022**: Users MUST be able to list, open and continue their earlier chats and to list and read their
  saved reports, also while blocked or paused.
- **FR-028**: A report MUST open beside the chat, read only, with a button to copy its text. Changing a report
  is done by asking in the chat, which saves a new version. If an open report is deleted, it MUST close.
- **FR-023**: The sidebar MUST show new chats, new reports and deletions without a reload.

**Ratings (needs spec 003)**

- **FR-024**: Users MUST be able to rate an answer good or bad with an optional comment. Until spec 003 is
  built, the web chat MUST NOT show rating buttons.

**Use**

- **FR-025**: The web chat MUST be usable with only a keyboard, and progress and answers MUST be announced
  to screen readers.
- **FR-026**: The web chat and the assistant MUST run on one computer without Docker, using documented
  steps.

### Key Entities

- **Proof of identity**: states which executive sends a request and which brands they may see. Signed and
  valid for a limited time.
- **Running question**: a question being worked on in one chat, at most one per executive. Has progress steps, and ends with an answer,
  a failure or a stop.
- **Waiting deletion**: the reports shown for confirmation. Belongs to one chat and is valid only until it is
  answered or cancelled.
- **Executive, chat, message, report, block, turn record**: as defined in spec 001.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In all access tests (missing, changed, expired or another executive's identity), 0 requests
  return data or change anything.
- **SC-002**: The safety and deletion test sets of spec 001 give the same results through the web chat as
  through the CLI.
- **SC-003**: Users see the first progress step within 2 seconds of sending a question.
- **SC-004**: After pressing Stop, users can send the next question within 2 seconds.
- **SC-005**: Every simulated failure ends in a plain message, and the page stays usable in 100% of cases.
- **SC-006**: After a reload during a running question, the answer is in the chat in 100% of tests.
- **SC-007**: A new person can open the web chat and get a first answer using only the setup instructions.

## Assumptions

- Spec 001 is finished before this one is built. Planning can start now.
- Choosing a demo executive replaces a login, as confirmed by the client for the prototype.
- The web chat runs on one computer for a few people at a time. It is not published on the internet.
- It is made for current desktop browsers. It stays readable on a phone, but is not designed for it.
- Conversations and the interface are in English.
- Chats cannot be deleted or renamed, as in the CLI.
- The sidebar lists the 20 most recently used chats, as in the CLI, and all reports.
- In a reopened chat, earlier choices are shown as text and are no longer buttons, because only the text of an
  answer is stored. For the same reason, the short code of an old failure is shown only until the assistant is
  restarted or the next question is asked.
- Dates of chats and reports are shown in the user's local time. Periods in answers stay in UTC.

**Out of scope for this spec**: real login, Docker and the full user guide (spec 006), what happens with
ratings (spec 003), preferences screens, the suggestion review command, trace and statistics screens,
charts, file export, and sharing chats or reports.
