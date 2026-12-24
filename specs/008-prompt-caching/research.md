# Research: Prompt caching

Sources: the provider's pages on prompt caching and pricing (read on 2026-12-24), and the installed PydanticAI.

| Question | Answer |
|---|---|
| Prices for Claude Sonnet 5.6, per million tokens | Input $2.00, filling the cache $2.50, reading it $0.10, output $10.00 |
| Smallest text that can be cached | 512 tokens for Sonnet 5.6 and Haiku 5.5. Shorter text is processed normally, without an error |
| How long | Five minutes after the last use |
| Order | Tools, then instructions, then messages. A change makes everything after it new |
| Where PydanticAI puts the mark | After the last literal instruction. Ours are `analyst.md` and `definitions.md`. The session and the examples are functions and come later |
| Input tokens in PydanticAI | All of them, including those read from and written to the cache |
| Who can use a cache | Only the same organization, and on the Claude API the same workspace. It is kept in memory only |

A turn with two or more calls saves money. A single call fills the cache and costs up to 25% more for that text, unless another
turn uses it within five minutes.
