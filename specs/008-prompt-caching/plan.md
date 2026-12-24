# Implementation Plan: Prompt caching

**Branch**: `008-prompt-caching` | **Date**: 2026-12-24 | **Spec**: [spec.md](spec.md)

## Summary

Switch on the provider's cache for the analyst with two settings, count each kind of token at its own price, and show the
tokens from the cache. Decisions: [decisions.md](decisions.md). Facts: [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.11 | **Primary Dependencies**: PydanticAI v2, genai-prices, both already installed

**Storage**: the local trace file gets one optional number | **Testing**: pytest without network, then the small live set

**Constraints**: same text to the model, same safety checks, works with only a Gemini key | **Scale**: about 10 lines of code
in 7 files

## Constitution Check

| Principle | Result |
|---|---|
| I. Safety in code | Masking runs before the model as now. The shared part holds only files from the repository |
| III. Bounded resilience | No new call, loop or wait |
| IV. Traceable | Token use becomes more exact. Old traces stay readable |
| V. Grounded answers | Not touched |
| VI. Simple core | Settings of the library, no own code for caching |

No violations, also after the design.

## Project Structure

```text
assistant/agent.py            the two settings, and the usage of each call
assistant/llm/models.py       estimate_cost with all kinds of tokens
assistant/models.py           TurnRecord.cached_tokens
assistant/tracing/trace.py    sum per turn
assistant/tracing/report.py   trace and stats views
assistant/tracing/export.py   usage for Langfuse
evals/__main__.py             cached_share
tests/                        test_llm, test_agent, test_trace, test_trace_report, test_export, test_evals
```

There is no `contracts/` folder: no interface changes.
