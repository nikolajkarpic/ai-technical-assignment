# Architecture decisions: Agent API and Web Chat

The plan treats these as constraints. D1 to D4 come from the architecture interview. The rest follow from
the requirements or the existing code. The decisions of spec 001 still apply.

## D1. The browser talks only to Next.js

- **Decision**: browser → Next.js server → FastAPI. The Next.js server signs the JWT and forwards requests.
- **Why**: neither the secret nor the token reaches the browser, and no CORS is needed. The Next.js server
  stands in for the company sign-on of the production design.
- **Rejected alternatives**: the browser calls FastAPI directly (token in the browser, CORS, renewal);
  FastAPI signs the token itself (it would trust its own tokens, unlike production).

## D2. Server-sent events for progress and the result

- **Decision**: sending a message starts a background run and returns at once. The page follows the run over
  an event stream. The stream first repeats what already happened, then continues live.
- **Why**: chosen by the user for instant progress. Repeating from the start makes a reload and a lost
  connection the same simple case.
- **Consequence**: the final answer arrives as one event. It is never split.
- **Rejected alternatives**: polling once a second (simpler, but slower to react).

## D3. Next.js, TypeScript, Tailwind and shadcn/ui

- **Decision**: shadcn/ui components, only those that are used. `react-markdown` with `remark-gfm` shows
  answers, without raw HTML and without images.
- **Why**: accessible menu, panel and buttons are ready. Images are left out because loading one would send a
  request to another site.
- **Rejected alternatives**: own components only; a chat library such as assistant-ui (built around
  word-by-word streaming).

## D4. pytest for the API, a few Playwright tests for the page

- **Decision**: all API rules are tested offline with pytest. About 6 Playwright tests run the page against
  the real API with fake models and a fake BigQuery.
- **Why**: reload, stop and switching happen in the browser and break unnoticed otherwise.
- **Rejected alternatives**: a manual checklist only; component tests for one screen.

## D5. The API builds the access scope from the verified JWT

- **Decision**: the token carries user, name and brands. The API verifies it and builds the same `Scope`
  object as the CLI. It does not look the user up in `executives.toml`. The Next.js server reads that file to
  offer the executives and fill the token.
- **Why**: R9.3, and the production design works the same way.
- **Consequence**: the core gets a way to start from a `Scope`, not only from a user ID.
- **Details**: HS256 only, checked issuer and audience, valid for 60 seconds, signed anew for each request, so
  nothing has to be renewed. The API does not start without a secret of at least 32 characters.

## D6. Sessions and runs live in the memory of one API process

- **Decision**: one `Session` and at most one run per executive, in a dictionary. One worker process.
- **Why**: the core keeps running questions and waiting deletions in memory on purpose, and private values the
  user typed must not be stored. It also gives the "one question per executive" rule for free.
- **Limit**: a restart loses a running question, and the API cannot run as several copies. Production needs
  requests of one user to reach the same instance, or shared state. This is design-only.
- **Rejected alternatives**: Redis or a runs table (a service or a table for three demo users).

## D7. Small additions to the core, no rules in the API

- **Decision**: `service.py` gets three additions: start from a `Scope`, read a chat without opening it, and a
  callback with the masked message. Nothing else in the core changes.
- **Why**: today `open_chat` stops the running question and cancels a deletion, so it cannot be used just to
  read. The masked message is not in any result.

## D8. Confirming a deletion is a separate operation with fixed values

- **Decision**: the page sends the request number and `yes`, `no` or a number. The API rejects anything else.
  A typed message goes the normal way, and the core then cancels the waiting deletion itself.
- **Why**: a button must never turn into a chat message. The core still decides whether the confirmation is
  valid.

## D9. The chosen executive belongs to the browser tab

- **Decision**: executive and chat number are kept in `sessionStorage`. The executive is part of the path of
  every request to the Next.js server.
- **Why**: a reload keeps them and a new tab asks again, as the spec requires. A cookie would be shared by all
  tabs. An event stream cannot send its own headers, so the path is used.
- **Limit**: anyone who can open the page can choose any executive. That is the demo shortcut of R9.3.

## D10. Not built

Login, token renewal, rate limits per IP, several API copies, API versions, and rating endpoints (with spec
003).
