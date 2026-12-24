# Quickstart: check prompt caching

1. `python -m pytest -q`: all tests pass, without a network or keys.
2. `python -m assistant`, then ask "What was our revenue last month?". Note the code below the answer.
3. `python -m assistant trace <code>`: the second model call shows tokens from the cache, and so does the header.
4. `python -m evals pr --judge claude-haiku-5-5`: no new failing case. `cached_share` in `evals/results.jsonl` is above 0.
5. With only a Gemini key, the same question works, with 0 tokens from the cache unless Gemini reports its own.
