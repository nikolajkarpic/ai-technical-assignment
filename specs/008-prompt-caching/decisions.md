# Decisions: Prompt caching

Taken from the code and the provider's documentation. The owner asked for the feature and left the design open.

## 1. Two settings on the analyst agent

- **Decision**: `anthropic_cache_instructions` and `anthropic_cache` in the analyst's `model_settings`, both for five minutes.
- **Why**: PydanticAI does the rest. The first one marks the end of the fixed instructions, and the tools come before them, so
  both are shared by all users. The second one moves along with the steps of a turn. Gemini ignores both.
- **Rejected**: markers set by our own code. The settings in `build_model`, because the safety check and the judge would then pay
  25% more for text that is rarely or never used again. One hour, because filling the cache would cost twice the normal price.

## 2. Costs from all kinds of tokens

- **Decision**: `estimate_cost` gets the whole usage of the response instead of two numbers.
- **Why**: the price library knows the price of each kind. Input tokens include the cached ones, so today's formula would be too
  high.
- **Rejected**: our own price table.

## 3. One new number per turn

- **Decision**: `cached_tokens` (read from the cache) for a call, a turn, the statistics and the evaluation. A call also shows
  `cache_write_tokens`.
- **Why**: it answers "does caching work?". The default is 0, so older trace files stay readable.
- **Rejected**: a new table or a separate report.

## 4. No switch

- **Decision**: caching is always on.
- **Why**: it changes no answer. A setting that nobody changes is only more to test.
