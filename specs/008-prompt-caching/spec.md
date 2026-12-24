# Feature Specification: Prompt caching

**Feature Branch**: `008-prompt-caching`

**Created**: 2026-12-24

**Status**: Draft

**Input**: User description: "Spec 008 Prompt caching. The parts of a Claude request that repeat (tool definitions, fixed
instructions, and the earlier steps of the same turn) are cached at the provider, so that a message costs less, with the same
model and the same answers. Costs in traces, stats, Langfuse and evaluation results must count cached tokens at their real
price, and show how many tokens came from the cache. Gemini and a run without caching keep working as now. Measure the saving
with the small pr evaluation set, with Claude Haiku as judge and never Claude Opus."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A message costs less (Priority: P1)

The assistant calls the model several times for one message, and sends the same long text each time. The owner wants to pay for
that text once, with the same model and answers.

**Why this priority**: The cost is the reason for this feature.

**Independent Test**: Ask one question that needs a query. The second model call reads the repeated text from the cache.

**Acceptance Scenarios**:

1. **Given** a question that needs a query, **When** the model is called again in the same turn, **Then** the fixed text and the
   earlier steps are read from the cache.
2. **Given** a message by another user within five minutes, **When** the model is called, **Then** the fixed text is read from
   the cache, and nothing about the first user is part of what is shared.
3. **Given** only a Gemini key, **When** a question is asked, **Then** everything works as before.

---

### User Story 2 - Costs are right and the saving is visible (Priority: P2)

The owner looks at a trace, the statistics, Langfuse or an evaluation result, and sees the real cost and how much came from
the cache.

**Why this priority**: Without it, the reported costs would be too high, and nobody could see whether caching works.

**Independent Test**: Give known numbers of tokens, and compare the cost with the price list.

**Acceptance Scenarios**:

1. **Given** a model call that read and wrote cached text, **When** its trace is shown, **Then** each kind of token is counted
   at its own price, and the tokens from the cache are shown.
2. **Given** a trace from before this feature, **When** it is shown, **Then** it still works, with zero tokens from the cache.

### Edge Cases

- The cache has expired or was never filled: the message works and costs a little more than without caching.
- A turn with a single model call: it pays for filling the cache, and only the fixed text can be used again.
- The first Claude model fails and another one takes over: each model has its own cache. The answer is not affected.
- The minute changes during a turn: the instructions stay the same for the whole turn, as they do now.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The analyst's fixed text (tools, instructions and definitions) MUST be cached so that it can be used again by later
  calls, turns, chats and users.
- **FR-002**: The earlier steps of a turn MUST be cached for the later steps of the same turn.
- **FR-003**: What is shared between users MUST NOT contain anything about a user, a brand limit, an example or a message.
- **FR-004**: The text that the model receives, the model order and all safety checks MUST stay the same.
- **FR-005**: The cost of a call MUST count normal, cache-writing and cache-reading tokens at their own prices.
- **FR-006**: The trace of a call and of a turn, the statistics, Langfuse and the evaluation results MUST show the tokens that
  were read from the cache.
- **FR-007**: Older trace files MUST still be readable.
- **FR-008**: Gemini models MUST work as before.
- **FR-009**: The saving MUST be measured with real calls and written down, together with what was not measured.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the small evaluation set, the average message costs at least 30% less than the same tokens cost without a cache.
- **SC-002**: The small evaluation set passes as before, with no new failing case.
- **SC-003**: The reported cost of a call matches the provider's price list for the reported tokens.

## Assumptions

- The cache is kept for five minutes after its last use. One hour doubles the price of filling it, which only pays off for
  chats with long pauses.
- Only the analyst uses the cache. The safety check and the judge make one short call on a cheap model, so there is little to
  save.
- There is no switch to turn caching off. It changes no answer, and the worst case is a slightly higher price.
- The provider keeps cached content in memory only and separates organizations. The content is masked before, as now.
- Out of scope: Gemini caching, caching across turns of the conversation itself, shorter instructions, and another model.

## Clarifications

### Session 2026-12-24 (answered from the code and the provider's documentation, no question for the owner was left)

- Q: Is the fixed text long enough to be cached? → A: Yes. The minimum for Claude Sonnet 5.6 and Haiku 5.5 is 512 tokens. The two
  instruction files alone are about 14,500 characters.
- Q: Can one user see something of another through the cache? → A: No. A cache only saves the work of reading the same text again.
  The shared part is the same for everyone, and the user, brands and examples come after it (FR-003).
- Q: Does the current time in the instructions break the cache? → A: Not the fixed text, which comes before it. It is why an
  earlier turn's steps are not used again in the next turn. That stays out of scope.
- Q: How is "before" measured without paying for a second run? → A: From the same run. The same tokens are counted once at the full
  input price and once as they were billed.
- Q: What do input tokens mean from now on? → A: As before, all of them, including the ones from the cache. The cached ones are
  also shown on their own.
