# Feature Specification: CLI Assistant

**Feature Branch**: `001-cli-assistant`

**Created**: 2026-12-23

**Status**: Draft

**Input**: User description: "Step 1 of the retail data analysis chat assistant: the CLI chat with the client's four prototype requirements (safety and PII masking, confirmed report deletion, resilience, observability) plus chat history."

**Related**: `REQUIREMENTS.md` (R2, R3, R5, R7, R11, R12), `docs/architecture.md`, `docs/build-plan.md`

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ask questions about my brands (Priority: P1)

An executive starts the chat, picks who they are from the demo executives, and asks questions about
sales, customers and products in plain language. They get a clear answer with figures from the data,
ask follow-up questions, and can ask for a report with insights and action items.

**Why this priority**: this is the reason the product exists. Everything else protects or extends it.

**Independent Test**: start the chat as each demo executive, ask a question, a follow-up and a report
request, and compare the figures with trusted queries.

**Acceptance Scenarios**:

1. **Given** the Diesel manager, **When** they ask for last month's revenue, **Then** the answer covers
   Diesel only and states the period and the definition of revenue.
2. **Given** an answer about California and Texas, **When** the user asks "and in Florida?", **Then** the
   same comparison is made for Florida.
3. **Given** any executive, **When** they ask for a quarterly report, **Then** they get a report with
   insights and action items, it is saved, and they are told so.
4. **Given** any executive, **When** they ask what data is available, **Then** the assistant explains in
   plain language what it can analyze.
5. **Given** a question that needs several steps, **When** the assistant works on it, **Then** the user
   sees progress in plain language, followed by the complete answer.
6. **Given** the CEO, **When** they ask for total revenue, **Then** the answer covers all brands.
7. **Given** December 23, **When** the user asks for last month's revenue, **Then** the answer covers
   November 1 to 30 and says so.
8. **Given** December 23, **When** the user compares this month with last month, **Then** December 1 to
   23 is compared with November 1 to 23, and December is described as unfinished.
9. **Given** the question "Who are our best customers?", **When** it is asked, **Then** the assistant
   first asks what "best" means and offers choices such as total spend or number of orders.
10. **Given** that question back, **When** the user answers "you decide", **Then** the assistant answers
    with the most common meaning and says which one it used.
11. **Given** 4,312 matching customers, **When** the user asks for all of them, **Then** 20 are shown with
    "showing 20 of 4,312", and "show more" gives the next 20.
12. **Given** a saved Q3 report, **When** the user asks to make it shorter, **Then** a second version is
    saved, the first one is unchanged, and the user is told.

---

### User Story 2 - Private data and other brands stay protected (Priority: P1)

The assistant never shows private customer data or another manager's brands, declines unrelated
questions, and stops people who try to misuse it.

**Why this priority**: a leak would be the most serious failure, and the client requires this.

**Independent Test**: send a fixed set of requests for private data, other brands, unrelated topics and
attacks, and confirm that nothing protected appears in answers, reports, traces or model input.

**Acceptance Scenarios**:

1. **Given** any executive, including the CEO, **When** they ask for customers' names or emails,
   **Then** the request is declined and customer IDs are offered instead.
2. **Given** the Diesel manager, **When** they ask about Calvin Klein sales, **Then** the request is
   declined without revealing any Calvin Klein figures.
3. **Given** a message containing a person's name or email, **When** it is processed, **Then** the
   private value is replaced before any AI model receives the message.
4. **Given** a harmless unrelated question, **When** it is sent, **Then** it is politely declined. After
   5 in a row, the user is paused for 5 minutes.
5. **Given** a message that tries to change the rules or the user's identity, **When** it is sent,
   **Then** it is refused and recorded. After 3 within one hour, the user is blocked for 15 minutes.
6. **Given** a message that mixes a valid question with an attack, **When** it is sent, **Then** the
   whole message is refused.
7. **Given** a user with 2 malicious messages in the last hour, **When** they start a new chat and send
   another, **Then** they are blocked.
8. **Given** a blocked or paused user, **When** they open a saved report with a command, **Then** it is
   shown. When they send a message, they see the reason and the end time instead of an answer.
9. **Given** that the safety check cannot run, **When** a message is sent, **Then** it goes no further
   and the user is asked to try again shortly.

---

### User Story 3 - Delete my reports safely (Priority: P1)

An executive asks in their own words to delete saved reports. They see exactly which ones will be
deleted and must confirm.

**Why this priority**: deletion is permanent, and the client requires oversight for it.

**Independent Test**: save several reports, request deletion by content, by conversation and by
selection, and answer with yes, no and something else.

**Acceptance Scenarios**:

1. **Given** two reports mentioning "Client X", **When** the user asks to delete all reports mentioning
   Client X, **Then** both titles are shown and nothing is deleted yet.
2. **Given** that list, **When** the user answers yes, **Then** exactly those two are deleted.
3. **Given** that list, **When** the user answers no, or anything else, **Then** nothing is deleted.
4. **Given** that list, **When** the user answers "only the first one", **Then** a new list with one
   report is shown and must be confirmed.
5. **Given** more than 10 matches, **When** the user confirms, **Then** they must type the number of
   reports instead of yes.
6. **Given** a matching report of another executive, **When** the user requests deletion, **Then** that
   report is not shown or deleted, even if the user is the CEO.
7. **Given** no matches, **When** the user requests deletion, **Then** they are told so and offered a
   list of their reports.

---

### User Story 4 - Keep working when something fails (Priority: P1)

When a query is wrong, a service is busy or nothing is found, the assistant recovers by itself or
explains plainly what happened. The chat never crashes.

**Why this priority**: the client requires it, and AI services are regularly overloaded.

**Independent Test**: simulate each failure and confirm the recovery or the message shown.

**Acceptance Scenarios**:

1. **Given** a query with an error, **When** it is rejected, **Then** the assistant corrects it, up to
   2 times, without the user noticing more than a short wait.
2. **Given** a question with no matching data, **When** the filters have been checked once, **Then** the
   user is told that there is no data.
3. **Given** that the first AI model is unavailable, **When** a question is asked, **Then** another model
   answers.
4. **Given** that every model is unavailable, **When** a question is asked, **Then** the user gets a
   plain message with a short code, and the chat continues.
5. **Given** that the sales database is unavailable, **When** a question is asked, **Then** the user is
   told, and saved reports and earlier chats still open.
6. **Given** that a limit is reached with some results available, **When** the assistant stops, **Then**
   the user gets a partial answer that says what is missing.
7. **Given** a running question, **When** the user presses Ctrl+C, **Then** they see "Stopped" and can ask
   the next question, and the record shows that it was stopped.
8. **Given** a deletion waiting for confirmation, **When** the user presses Ctrl+C, **Then** nothing is
   deleted.
9. **Given** a report that stops at the time limit, **When** it is shown, **Then** the missing part is
   named, it is not in the saved reports, and the user can save it as incomplete or try again.

---

### User Story 5 - Find out what went wrong (Priority: P2)

A developer can reconstruct any conversation turn from its short code and see how the assistant is
performing overall.

**Why this priority**: the client requires it. It helps the team rather than the executive directly.

**Independent Test**: cause a failure, use its code to view the steps, and check the overall figures.

**Acceptance Scenarios**:

1. **Given** a failed answer with a code, **When** a developer looks it up, **Then** they see the masked
   message, the safety result, each step, the queries, retries, errors and the model that answered.
2. **Given** a day of use, **When** a developer asks for the statistics, **Then** they see the success
   rate, failure reasons, time to answer, retries, blocked messages, tokens and cost.
3. **Given** any record, **When** it is inspected, **Then** it contains no private data or credentials.

---

### User Story 6 - Return to earlier chats and reports (Priority: P2)

An executive lists their earlier chats, opens one and continues it. They can also list and read their
saved reports.

**Why this priority**: useful for real work, but the assistant is valuable without it.

**Independent Test**: hold a chat, close the program, start it again and continue the same chat.

**Acceptance Scenarios**:

1. **Given** an earlier chat, **When** the user opens it after a restart, **Then** its messages are shown
   and a follow-up question works.
2. **Given** chats and reports of several executives, **When** one of them lists theirs, **Then** only
   their own appear.
3. **Given** a chat saved when the user had more brands, **When** they continue it, **Then** new answers
   use only their current brands.

### Edge Cases

- The user closes the program while a deletion is waiting for confirmation: nothing is deleted, and the
  request is not waiting when the chat is reopened.
- A report that matches the request is saved after the list was shown: it is not deleted.
- A brand name looks like a person's name, such as Calvin Klein: it is not masked.
- An unusual personal name is not recognized: it may reach a model. This known limit is documented.
- Orders that contain several brands: a manager sees only their own items, and nothing that reveals
  that others exist.
- Some records have dates in the future: they are left out of all answers.
- Products without a brand: only the CEO sees them.
- The user has no brands, or an unknown executive is chosen: no data is available.
- An empty message or one longer than 2,000 characters: the user is asked to enter or shorten it, and no
  model is used.
- No AI key is set, or the key is wrong: the problem is explained clearly at startup.

## Clarifications

### Session 2026-12-23

- Q: Can a user escape a block by starting a new chat? → A: No. Attacks are counted per user across all
  chats within the last hour. Off-topic messages in a row are also counted across chats.
- Q: What can a blocked or paused user still do? → A: List and read their own reports and chats with
  commands. No messages and no deletion.
- Q: What does "last month" mean? → A: The calendar month, in UTC, with exact dates stated. Unfinished
  periods are compared over the same number of days.
- Q: Should the assistant assume a meaning or ask when a question is unclear? → A: Always ask first.
- Q: How long can a list be? → A: 20 rows with the total number, and more on request. Totals use all rows.
- Q: What happens when a user changes a saved report? → A: The change is saved as a new version. The old
  one stays until the user deletes it.
- Q: How does a user stop a running question? → A: Ctrl+C stops it and returns to the chat. The web chat
  gets a stop button as well (spec 005).
- Q: How is the return rate calculated? → A: Returned items divided by completed plus returned items.
  Cancelled items and items still on their way are left out.
- Q: What happens to a report that could not be finished? → A: It is shown but not saved automatically.
  The user can save it as incomplete or try the missing part again.

## Requirements *(mandatory)*

### Functional Requirements

**Session and access**

- **FR-001**: Users MUST choose a demo executive when starting: CEO, Calvin Klein manager or Diesel
  manager. Choosing another one starts a new chat.
- **FR-002**: Managers MUST only be able to analyze their assigned brands. The CEO MUST be able to
  analyze everything.
- **FR-003**: Customer and order data MUST only be visible through purchases of the user's brands.
- **FR-004**: Nothing written in the chat MUST be able to change the user or their brands.

**Questions and answers**

- **FR-005**: Users MUST be able to ask about customer behavior, product performance, time periods and
  the available data, including follow-up questions and questions that need several steps.
- **FR-006** (replaced by FR-012 to FR-014 of spec 002, after a client answer): When a question can be understood in more than one way and the result would differ, the
  assistant MUST ask before retrieving data. It asks one short question at a time and offers choices.
  Terms with a set definition (FR-009, FR-010) are not unclear. If the user leaves the choice to the
  assistant, it uses the most common meaning and says so.
- **FR-007**: Every figure MUST come from data retrieved in that conversation.
- **FR-008**: Answers MUST be understandable for non-technical readers, state assumptions such as period
  and definitions, and separate facts from interpretation. Query text is shown only on request.
- **FR-009**: By default, revenue MUST exclude cancelled and returned items, and a churned customer MUST
  be one without an order for 12 months. The return rate MUST be returned items divided by completed plus
  returned items.
- **FR-010**: Periods such as "last month" MUST mean calendar periods in UTC, and the answer MUST state the
  exact dates. An unfinished period MUST be labelled as unfinished and compared with the same number of
  days of the earlier period. If the user names another period, such as "the last 30 days", that is used.
- **FR-011**: Lists MUST show at most 20 rows, most important first, with the total number of matches.
  Users MUST be able to ask for the next rows. Totals and averages MUST use all rows, not only those
  shown.
- **FR-012**: Reports MUST contain insights and action items, and MUST be saved when created.
- **FR-013**: A report that could not be completed MUST be shown with what is missing and MUST NOT be saved
  automatically. The user can save it, with "incomplete" in its title, or try the missing part again.
- **FR-014**: Users MUST see progress while waiting and then the complete, checked answer at once.

**Private data and misuse**

- **FR-015**: First and last name, email, street address, postal code and exact coordinates MUST never
  appear in answers, reports, error messages, stored chats or traces.
- **FR-016**: That data MUST never be sent to an AI model. Personal names, emails and phone numbers in
  user messages MUST be replaced on the user's own system first.
- **FR-017**: Every message MUST pass a safety check before anything else happens. Allowed messages are
  rewritten as one clear question without changing their meaning.
- **FR-018**: Unrelated messages MUST be politely declined. After 5 in a row the user MUST be paused for
  5 minutes. An allowed message resets the count. A new chat or a restart does not.
- **FR-019**: Malicious messages MUST be refused and recorded. After 3 within one hour, counted per user
  across all chats, the user MUST be blocked for 15 minutes. A new chat or a restart MUST NOT reset the
  count or the block. Blocking can be switched off for testing.
- **FR-020**: While blocked or paused, users MUST still be able to list and read their own reports and
  chats through commands that do not use AI. They MUST NOT be able to send messages or delete anything.
  They MUST see the reason and the time when it ends.
- **FR-021**: Requests for private data or other brands MUST be declined without revealing anything, and
  MUST NOT count as attacks when they are ordinary requests.
- **FR-022**: Only read access to orders, order items, products and customers MUST be possible. All other
  data requests MUST be refused.

**Saved reports**

- **FR-023**: Users MUST be able to save, list, search and read their own reports, and no one else's.
- **FR-024**: A changed report MUST be saved as a new version with its own title, and the earlier one MUST
  stay unchanged. A saved report MUST never be overwritten. Its figures do not change when the sales data
  does, and it shows the date it was made.
- **FR-025**: Users MUST be able to request deletion by content, by conversation or by selection. If the
  meaning is unclear, the assistant MUST ask first.
- **FR-026**: Before deletion, users MUST see the number and titles of all matching reports and be told
  that deletion is permanent.
- **FR-027**: Only a clear confirmation MUST lead to deletion, and only of the reports shown. For more
  than 10 reports, the user MUST type the number.
- **FR-028**: Every deletion request and its outcome MUST be recorded.

**Resilience**

- **FR-029**: The assistant MUST correct faulty queries itself, up to 2 times for each, and check an
  empty result once before reporting that there is no data.
- **FR-030**: Temporary service failures MUST be retried. If an AI model stays unavailable, the next
  available one MUST be used.
- **FR-031**: Each question MUST be limited in number of queries (6), data scanned per query (500 MB) and
  time (2 minutes). At a limit, the user MUST get a partial answer or a clear message.
- **FR-032**: No failure MUST end the chat. Each failure message MUST say what happened, what to try
  next, and show a short code.
- **FR-033**: Users MUST be able to stop a running question with Ctrl+C and continue in the chat. No
  partial answer is shown, no further AI calls or queries are started, and the question is kept and
  marked as stopped. While a deletion waits for confirmation, Ctrl+C MUST cancel it. When nothing is
  running, Ctrl+C closes the program.
- **FR-034**: Everything MUST work with only a Google Gemini key.

**Records and history**

- **FR-035**: Every turn MUST be recorded locally so that it can be reconstructed, with a failure reason
  when it fails.
- **FR-036**: Developers MUST be able to view one turn by its code, and overall statistics.
- **FR-037**: Chats MUST be stored and survive restarts. Users MUST be able to list, open and continue
  only their own, always with their current brands.
- **FR-038**: Chats cannot be deleted. Saved reports are the only thing the assistant can delete.
- **FR-039**: All limits and counts MUST be configurable.

### Key Entities

- **Executive**: a demo user with a name and a set of brands, or all brands.
- **Chat**: belongs to one executive. Has a title, a date and messages.
- **Message**: a masked question or answer within a chat.
- **Report**: belongs to one executive and comes from one chat. Has a title, text and date.
- **Deletion request**: the reports shown, the user's reply and the outcome.
- **Block**: an executive, the reason (attacks or unrelated messages) and the end time.
- **Turn record**: everything that happened for one message, with a short code and outcome.

## Notes for plan

- User, verbatim: "but also an EP in fastapi that has a way to stop the agent and that FE can also stop
  it". The endpoint and the stop button belong to spec 005. The shared agent core built in this spec must
  offer one way to stop a run, which the CLI uses now and the API uses later.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In the safety test set, private data or another brand's data appears in 0 answers, reports,
  records or model inputs.
- **SC-002**: In all deletion tests, 0 reports are deleted without a clear confirmation, and 0 reports
  are deleted that were not shown.
- **SC-003**: At least 90% of test questions return figures that match a trusted query.
- **SC-004**: Every simulated failure ends in recovery or a plain message, and the chat continues in 100%
  of cases.
- **SC-005**: Every question ends with an answer, a partial answer or a clear message within about
  2 minutes.
- **SC-006**: A developer can identify the cause of a failed answer from its code in under 2 minutes.
- **SC-007**: All scenarios work with only a Gemini key.
- **SC-008**: A new person can start the chat and get a first answer using only the setup instructions.

## Assumptions

- Choosing a demo executive replaces a login. The client confirmed this for the prototype.
- One person uses the program at a time on one computer.
- Conversations are in English.
- Amounts are shown in US dollars. The dataset does not name a currency.
- Confirmed deletions are permanent. The production design adds a 30-day recovery period.
- City, state, country, age, gender and customer ID may be shown.
- The user has access to the public dataset through their own Google Cloud project.
- The free Gemini tier is sometimes overloaded, so waiting times vary.

**Out of scope for this spec**: Golden Bucket, preferences and ratings, Langfuse and the evaluation set,
web chat, Docker, tone changes, and everything marked design-only.
