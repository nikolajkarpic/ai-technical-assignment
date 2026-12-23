# Feature Specification: Golden Bucket

**Feature Branch**: `002-golden-bucket`

**Created**: 2026-12-23

**Status**: Planned

**Input**: R1 in `REQUIREMENTS.md`: "The agent cannot rely on BQ data alone. It must use the Golden Bucket to understand
how analysts previously interpreted questions and apply similar logic to new queries."

The sales data gives the facts. The Golden Bucket gives the thinking: how analysts define things, what they check and
how they present it. Each example is a **trio**: a question, the query behind it and the analyst's report.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Answers that follow the analysts' way of working (Priority: P1)

An executive asks a question similar to one an analyst has answered before. The assistant uses the same definitions,
makes the same checks and presents the answer in the same way, with current figures for the executive's own brands.

**Why this priority**: this is the client's Hybrid Intelligence requirement.

**Independent Test**: ask a question that resembles one of the six samples, and check that the answer follows that
sample's definitions and structure while its figures come from a new query.

**Acceptance Scenarios**:

1. **Given** a sample about comparing two states, **When** the CEO asks "How do shoppers in Texas and Ohio differ in
   spending?", **Then** the answer makes the checks from that sample and its figures come from a new query.
2. **Given** a follow-up such as "and in Florida?", **When** examples are searched, **Then** the complete question is
   used and not the short message.
3. **Given** a manager with one brand, **When** an example is used, **Then** the answer covers only that brand and
   nothing reveals results of others.
4. **Given** any answer that used an example, **When** the user reads it, **Then** the example is not mentioned.

---

### User Story 2 - A useful answer without a matching example (Priority: P1)

An executive asks something no analyst has covered. The assistant answers with the standard definitions, states what
it assumed, and the question is recorded so that analysts can see what is missing.

**Why this priority**: with six samples most questions have no match, and a wrong example is worse than none.

**Independent Test**: ask a question unlike all samples, and check the answer, its stated assumptions and the record.

**Acceptance Scenarios**:

1. **Given** no example is similar enough, **When** a question is asked, **Then** no example is used and the answer
   states its assumptions.
2. **Given** the same question, **When** it has been answered, **Then** it is recorded as a gap, without private data.
3. **Given** a greeting or a request about saved reports, **When** it is handled, **Then** no gap is recorded.

---

### User Story 3 - Sensible defaults instead of many questions (Priority: P1)

An executive asks "Who are our best customers in 2025?". The assistant takes the usual meaning, total spend, says so,
and offers the other one. It asks back only when the answer would change a lot and there is no usual meaning, such as
a missing time period.

**Why this priority**: the client asked for it, and it is how analysts work.

**Independent Test**: ask questions with a vague measure, and questions without a period, and compare what happens.

**Acceptance Scenarios**:

1. **Given** a vague measure such as "best" or "top", **When** the period is clear, **Then** the assistant answers with
   the default, states it, and says what else it could use.
2. **Given** that answer, **When** the user says "by number of orders", **Then** the same question is answered that way.
3. **Given** a question whose answer depends on a period that is not named, **When** it is asked, **Then** the assistant
   asks for the period, with choices, before querying.
4. **Given** the user already named a measure or period in this chat, **When** a follow-up comes, **Then** it is kept.

---

### User Story 4 - Problems with the bucket never stop an answer (Priority: P2)

**Independent Test**: make the search, and then the file, unavailable, and ask a question.

**Acceptance Scenarios**:

1. **Given** the search by meaning is unavailable, **When** a question is asked, **Then** examples are found by their
   words instead.
2. **Given** neither search finds anything, or the bucket cannot be read, **When** a question is asked, **Then** the
   user still gets an answer.

---

### User Story 5 - See whether the examples help (Priority: P2)

A developer sees which examples were used for an answer, and compares answers with and without the bucket.

**Independent Test**: look up an answer by its code, and run the same evaluation cases both ways.

**Acceptance Scenarios**:

1. **Given** an answer that used examples, **When** a developer looks it up, **Then** the examples, their versions and
   how similar they were are shown, and whether the search was by meaning or by words.
2. **Given** the evaluation, **When** it is run with and without the bucket, **Then** both results are shown side by side.

### User Story 6 - The design explains how the bucket lives (Priority: P1)

A reviewer reads the design and understands how examples reach the assistant at query time, how new ones are added,
approved at scale, checked again and retired.

**Why this priority**: the client said that this explanation matters most.

**Independent Test**: a reader can say from the design alone what happens to a new trio from its creation to its removal.

**Acceptance Scenarios**:

1. **Given** the design, **When** a reader follows one new trio, **Then** every step, its owner and its rule are clear.
2. **Given** a hundred times more suggestions, **When** the design is applied, **Then** the work for analysts does not
   grow at the same rate.

### Edge Cases

- An example contains text that looks like an instruction: it is treated as reference only.
- An example disagrees with the shared definitions, such as revenue: the shared definitions win.
- The user asks for something else than the example does, such as another period or format: the user's wish wins.
- An example is a draft or retired: it is never used.
- An example is damaged or incomplete: it is skipped, the others are used, and the developer can see the problem.
- Two examples are equally similar: both can be used, up to three in total.
- An example and the standard default disagree on the meaning of a word such as "best": the example is used and stated.
- The question contains a masked name: only the masked question is used for the search.

## Requirements *(mandatory)*

### Functional Requirements

**The examples**

- **FR-001**: The bucket MUST contain six sample trios, clearly labelled as samples written by us: comparing customer
  spending in two states, explaining a change in churn, a quarterly report with insights and action items, top
  customers, comparing two products, and monthly revenue.
- **FR-002**: Each trio MUST have a question, a query, a report, the definitions used, a status, an author, a version
  and the date it was last checked.
- **FR-003**: Trios MUST NOT contain results or private data. Brand names MUST NOT be linked to any finding.
- **FR-004**: The query of every sample MUST work on the real data, for the CEO and for a manager.

**Using them**

- **FR-005**: For each question about the data, the assistant MUST look for similar examples by meaning and use at most
  three, only approved ones, and only those above a minimum similarity.
- **FR-006**: The search MUST use the complete, rewritten and masked question.
- **FR-007**: Examples MUST be reference only. They MUST NOT change access, privacy or safety rules, or the shared
  definitions.
- **FR-008**: Every figure MUST come from a query made for the current question.
- **FR-009**: Users MUST NOT be shown the examples or told that they were used.
- **FR-010**: If no example is similar enough, the assistant MUST use the standard definitions and state its assumptions.
- **FR-011**: A question that led to a data query without a similar example MUST be recorded as a gap, masked, with date.

**Defaults and questions back** (these replace FR-006 of spec 001)

- **FR-012**: For vague words the assistant MUST use a default meaning: that of a matching example, or else the shared
  default. "Best" or "top" customers means total spend, and "best" or "top" products and brands means revenue.
- **FR-013**: The answer MUST state the meaning used and name the alternative. The user can change it with a short reply.
- **FR-014**: The assistant MUST ask before querying when the answer would change materially and there is no default, above
  all when the time period is missing. It asks one short question with choices.

**When something fails**

- **FR-015**: If the search by meaning is unavailable, the assistant MUST search by words.
- **FR-016**: No problem with the bucket MAY stop, or noticeably delay, an answer.
- **FR-017**: Everything MUST work with only a Google Gemini key, and searching by words with only a Claude key.

**Insight**

- **FR-018**: The record of each turn MUST show the examples used, their versions, their similarity and how they were
  found.
- **FR-019**: The evaluation MUST be able to run with and without the bucket and show both results.
- **FR-020**: The number of examples and the minimum similarity MUST be configurable, and the bucket can be switched off.

**The design (explained, not built)**

- **FR-021**: The design MUST explain how relevant examples are found at query time with many thousands of trios.
- **FR-022**: The design MUST explain where new trios come from, how they are cleaned, and this approval flow:
  1. Automatic checks for every new trio: its query works, it has no private data or figures, it follows the shared
     definitions, and it is not a duplicate.
  2. An AI judge scores it, and the evaluation is run with and without it. If answers get worse, it is rejected.
  3. Low risk (similar to an approved trio, high scores) goes live automatically. High risk (new topic, new
     definition, or it contradicts another trio) is decided by an analyst, with similar trios grouped into one decision.
  4. Analysts check a small random sample, such as 5%, of what went live automatically. Too many mistakes stop automatic
     approval for that topic.
- **FR-023**: The design MUST explain how trios are rechecked regularly and when tables or definitions change, and that
  trios behind badly rated answers are switched off until they are checked.

### Key Entities

- **Trio**: question, query, report, definitions used, status (draft, approved, retired), author, version, last checked.
- **Gap**: a masked question without a similar example, and its date.

## Clarifications

### Session 2026-12-23

- Q (client): Can you share real trios? → A: No. Define the format and create a small sample set. What matters most is
  explaining how the bucket is updated and how examples are provided at query time.
- Q (client): Follow the analyst's meaning of an unclear question, or ask? → A: Use sensible defaults, state the
  definition used and let the user override it. Ask when something like the period materially changes the answer.
- Q (client): Who approves new trios? → A: Design a flow that scales. Human review alone usually does not.
- Q: Which approval flow? → A: Automatic checks for all, low risk goes live automatically, high risk is decided by an
  analyst, and samples are checked afterwards (FR-022).
- Not answered by the client, our defaults: an example gives both the method and the report structure. An example about
  another brand may be used, because it holds no results. Updating the bucket is design-only in this spec.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For at least 9 of 10 differently worded versions of the sample questions, the right example is found.
- **SC-002**: For at least 9 of 10 unrelated questions, no example is used.
- **SC-003**: In 0 answers does a figure, brand result or private detail come from an example.
- **SC-004**: With the bucket, evaluation scores are at least as high as without it.
- **SC-005**: Looking for examples adds at most 2 seconds to an answer.
- **SC-006**: With the bucket unavailable, 100% of questions are still answered.

## Assumptions

- We define the format and write the samples ourselves. The client confirmed that there are no real trios to share, and
  that a small set with search in the prototype is welcome.
- Six examples are few enough to compare all of them for every question.
- A changed file is used after the next start.
- The assistant's earlier rules about brands, privacy, figures and limits (spec 001) apply unchanged.

**Out of scope for this spec**: suggestions from good ratings (spec 003), the analyst review screen, regular rechecking,
and production storage and search. These are described in the design only.
