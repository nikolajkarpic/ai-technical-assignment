# Quickstart: checks for this feature

Commands: [contracts/compose.md](contracts/compose.md). Use a separate project name (`docker compose -p check006`) and other ports for
the first start, so that existing Langfuse data is not touched.

| # | Do | Expect |
|---|---|---|
| 1 | Fresh clone, `.env` with project and Gemini key, `docker compose up` | Web chat answers before Langfuse is ready |
| 2 | The same without `.env`, with environment variables | Works. With both, the environment wins |
| 3 | Leave out the Gemini key | The web chat names it |
| 4 | Log in to Langfuse as in the guide | Works. The trace is found by its code, and the evaluation cases are there |
| 5 | `docker compose stop web worker`, then ask | Answer as before, trace in the local file |
| 6 | `docker compose run --rm cli` | Shows chats made in the web chat |
| 7 | Save a report, `down`, `up --build` | The report is there |
| 8 | Start with an existing `.env.langfuse` and its data | Old password and traces still work |
| 9 | Docker first, then `python -m assistant langfuse` and the CLI without Docker | One set of passwords, and traces arrive |
| 10 | Search images (`docker history`, files) and Git for the keys | Nothing, except the demo login |
| 11 | `docker compose port` for all services | Only 127.0.0.1 |
| 12 | Guide without Docker, on a clean copy | CLI and web chat work |
| 13 | `python -m pytest -q` | All pass |
