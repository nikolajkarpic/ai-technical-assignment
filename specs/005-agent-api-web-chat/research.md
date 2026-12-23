# Research: Agent API and Web Chat

## R1. Does an event stream pass through Next.js without delay?

- **Decision**: a route handler returns the body of the FastAPI response and passes `request.signal` on.
- **Tested** on 2026-12-23 with the production build of Next.js 16.5.3, FastAPI 0.168.4 and Node 20.18, with
  compression accepted by the client: events arrived one per second, and FastAPI saw the closed connection at
  once when the client left. Web articles describe buffering problems, but none covered this version.
- **Headers**: `Cache-Control: no-cache, no-transform`.
- **Not tested**: another proxy in between, such as in Docker (spec 006).

## R2. Events in FastAPI

- **Decision**: the built-in `fastapi.sse` (`EventSourceResponse`, `ServerSentEvent`), no extra package.
- **Source**: [FastAPI documentation](https://fastapi.tiangolo.com/tutorial/server-sent-events/), and the test
  above.
- **Alternatives**: `sse-starlette`.

## R3. Reconnecting

- The browser's `EventSource` reconnects by itself, also after the server ends the stream. The page must
  close it when the `result` event arrives.
- The stream always starts from the first event of the run, and the page replaces what it shows. A run has
  about ten events, so `Last-Event-ID` is not needed.

## R4. When does a waiting deletion end?

| Case | What cancels it |
|---|---|
| Reload, another chat, switching back to this executive | Opening a chat always cancels it |
| Another message | The core, in `send` |
| List becomes ready while nobody follows the run | The API, 10 seconds after the run ends |
| Page closed and never opened again | Nothing deletes it. The next start or opened chat cancels it |

A connection that drops before the list arrives and does not come back within 10 seconds also cancels it. That is
the safe side.

## R5. Signing and verifying

- **Decision**: `jose` in Next.js, `PyJWT` in Python. The algorithm list is fixed to HS256, and `exp`, `iss`,
  `aud` and `sub` are required.
- **Secret**: `WEB_JWT_SECRET` in the root `.env`. The Next.js server reads only this value from the file with
  Node's `util.parseEnv`, or from its environment in Docker. It never gets the AI keys.
- **Brands**: `smol-toml` reads `executives.toml` on the Next.js server.

## R6. Requests from other websites

Another website open in the same browser could send requests to `localhost`. The Next.js server therefore
accepts changes only as JSON and only when the `Origin` header matches its own address. Both servers listen on
`127.0.0.1` only (`next start` listens on all addresses unless told otherwise).

## R7. Versions

| Package | Version | Needs |
|---|---|---|
| next | 16.5.3 | Node 20.9 or newer |
| react | 19.3.1 | |
| tailwindcss | 4.3.5 | |
| shadcn (command only) | 4.24.1 | Node 20.18.1 or newer |
| react-markdown, remark-gfm | 10.1.0, 4.0.1 | |
| jose, smol-toml | 6.3.1, 1.9.1 | |
| @playwright/test | 1.66.1 | Developers only |
| fastapi, uvicorn, PyJWT | 0.168.4, 0.58.0, 2.15.1 | Python 3.11 or newer |
| httpx | 0.29.0 | Tests only |

The Python packages resolve together with everything pinned in `requirements.txt` (checked with `uv pip compile`).
