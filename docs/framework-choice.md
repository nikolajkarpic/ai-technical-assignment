# Why PydanticAI instead of LangGraph

**Decision**: the agent is built with PydanticAI v2. LangGraph was the main alternative.

## The short version

This assistant is one agent with a few tools and strict rules around them. It is not a long workflow
with many branches. PydanticAI provides most of what the prototype requirements need as built-in
features, so there is less code of our own to write, test and explain. LangGraph is strongest when
the flow itself is complex, and here it is not.

## Experience

I have two years of experience in AI development, and have worked with PydanticAI for about one of them. I chose it for this agent
because it fits what the agent needs: typed tools, confirmation before deleting, limited retries and a fallback between models.

## Requirement by requirement

| Prototype requirement | With PydanticAI | With LangGraph |
|---|---|---|
| **Confirmed deletion** | A tool is marked as needing approval. The run ends, the CLI asks the user, and a new run continues with the answer. | Also well supported, through interrupts and a checkpointer. |
| **Recovery from bad SQL** | A tool raises `ModelRetry` with the error. The model corrects its query, up to a fixed limit. | Built as a loop in the graph, with our own counter. |
| **Cost control** | Limits on model requests and tokens are set per run. | A step limit is built in. Token limits are our own code. |
| **Model outage** | A fallback model takes over when the main one fails. | Added through LangChain model wrappers. |
| **PII check on the answer** | An output validator rejects the answer and asks for a clean one. | An extra node and edge that we write. |
| **Observability** | OpenTelemetry spans with token usage, and message content can be left out. | Usually LangSmith, or added instrumentation. |

Typed data is the other reason. Tool inputs, dependencies and structured answers are Pydantic models,
so invalid model output is caught before our code acts on it.

## What we checked

The PydanticAI column was tested offline with a simulated model on version 2.84.0:

- Deletion paused for approval and survived saving and reloading the conversation. "No" deleted
  nothing, and "yes" deleted only the listed items.
- A failing tool was retried up to its limit, then stopped.
- An endless tool loop was stopped by the request limit.
- A simulated 503 error switched to the backup model.
- An answer containing an email address was rejected and replaced.
- Traces recorded model calls and token usage without the message text.

The LangGraph column is based on general knowledge of the framework. We did not build the same test
with it.

## What does not depend on the framework

The SQL safety check, the product scope, PII detection and report ownership are our own code. They
run inside the tools and validators, so the model cannot skip them, and they could be reused with
another framework.

## What we give up

- **Built-in persistence.** LangGraph checkpointers save state automatically. We store the message
  history ourselves, in SQLite for the prototype and PostgreSQL in the production design.
- **A visible flow.** A graph can be drawn from the code. Our flow is documented in the architecture
  diagram instead.
- **A larger ecosystem.** LangGraph has more ready-made integrations and examples.

## When we would reconsider

LangGraph would be the better choice if the assistant grew into a long workflow with many branches,
parallel steps, or several approvals by different people over days.
