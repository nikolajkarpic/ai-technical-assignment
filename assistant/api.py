"""The web chat's way into the assistant: `python -m assistant.api`.

Checks who the user is and calls the service. It has no safety rule of its own. Everything runs on one event
loop, because the assistant is not thread-safe: use `async def` for every route and dependency.
"""

import asyncio
import logging
import os
import sqlite3
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Send

from assistant.cli import STORAGE_TEXT, WRONG_TEXT, _quiet_logging
from assistant.config import Settings, load_settings
from assistant.identity import IdentityError, SecretError, check_secret, verify_identity
from assistant.models import Scope
from assistant.service import Assistant, Session, Setup

logger = logging.getLogger("assistant.api")  # __name__ is "__main__" when run as a program

HOST, PORT = "127.0.0.1", 8000
MAX_BODY_BYTES = 64 * 1024
_STREAMS_S = 2  # open event streams would otherwise hold up the shutdown for as long as a page is open
_STOP_S = 5  # for stopped questions to be recorded

SETUP_FAILED_TEXT = "The setup could not be checked. Restart the assistant to try again."
NOT_READABLE_TEXT = "Your chats and reports cannot be reached right now. Please try again in a minute."
_INVALID_TEXT = "This request is not valid."
ERROR_TEXTS = {
    400: _INVALID_TEXT,
    401: "You are not signed in, or your access has ended. Reload the page and try again.",
    404: "This was not found.",
    405: _INVALID_TEXT,
    413: "This message is too long.",
    422: _INVALID_TEXT,
    503: NOT_READABLE_TEXT,
}


# Users


@dataclass
class Run:
    """One question that is being answered, or was."""

    run_id: str
    session: Session  # not always the user's current one: a new chat does not stop the question
    task: asyncio.Task


class UserState:
    """One verified user: the current session and the last question."""

    def __init__(self, assistant: Assistant, scope: Scope):
        self.assistant = assistant
        self.session = assistant.start_for(scope)
        self.run: Run | None = None

    def stop(self) -> None:
        self.assistant.stop(self.session)
        if self.run is not None:
            self.assistant.stop(self.run.session)

    def change_scope(self, scope: Scope) -> None:
        """`run` is kept, so that its end is still waited for."""
        self.stop()
        self.session = self.assistant.start_for(scope)


async def _current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
) -> UserState:
    state = request.app.state
    scope = verify_identity(credentials.credentials if credentials else None, state.secret)
    user = state.users.get(scope.user_id)
    if user is None:
        user = state.users[scope.user_id] = UserState(state.assistant, scope)
    elif user.session.scope != scope:
        user.change_scope(scope)
    return user


CurrentUser = Annotated[UserState, Depends(_current_user)]


# Routes. `create_app` puts the identity check in front of all of them, also of those that do not use CurrentUser.

router = APIRouter()


class RunInfo(BaseModel):
    run_id: str
    chat_id: int


class Status(BaseModel):
    checked: bool  # false: the setup check still runs, so the lists are not complete
    problems: list[str]
    warnings: list[str]
    run: RunInfo | None


@router.get("/status")
async def status(request: Request, user: CurrentUser) -> Status:
    setup, run = request.app.state.setup, user.run
    if run is not None and run.task.done():
        run = None
    return Status(
        checked=setup is not None,
        problems=setup.problems if setup else [],
        warnings=setup.warnings if setup else [],
        run=RunInfo(run_id=run.run_id, chat_id=run.session.chat_id) if run else None,
    )


async def _health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


# Errors


def _error(code: int, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"message": ERROR_TEXTS.get(code, WRONG_TEXT)}, code, headers)


async def _on_http_error(request: Request, error: HTTPException) -> JSONResponse:
    return _error(error.status_code, error.headers)


async def _on_no_identity(request: Request, error: IdentityError) -> JSONResponse:
    return _error(401, {"WWW-Authenticate": "Bearer"})


async def _on_invalid(request: Request, error: RequestValidationError) -> JSONResponse:
    return _error(422)  # the error holds the input


async def _on_storage_error(request: Request, error: sqlite3.Error) -> JSONResponse:
    logger.error("Storage failed: %s", type(error).__name__)
    return _error(503)


class _Outermost:
    """Limits the body and answers unexpected errors.

    FastAPI's own `max_body_size` answers in plain text. A handler for Exception would pass the error on to
    uvicorn, which logs its text.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: dict, receive: Receive, send: Send) -> None:
        size, started = 0, False

        async def limited_receive() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))  # counted, because Content-Length may be missing
            if size > MAX_BODY_BYTES:
                raise HTTPException(413)
            return message

        async def watched_send(message: Message) -> None:
            nonlocal started
            started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, watched_send)
        except Exception as error:
            logger.error("A request failed: %s", type(error).__name__)
            if scope["type"] == "http" and not started:
                await _error(500)(scope, receive, send)


# Start and end


async def _check_setup(app: FastAPI) -> None:
    try:
        app.state.setup = await app.state.assistant.check_setup()
    except Exception as error:
        logger.error("The setup check failed: %s", type(error).__name__)
        app.state.setup = Setup(problems=[SETUP_FAILED_TEXT])


async def _stop_all(users: list[UserState]) -> None:
    for user in users:
        user.stop()
    if tasks := [user.run.task for user in users if user.run is not None]:
        await asyncio.wait(tasks, timeout=_STOP_S)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    check = asyncio.create_task(_check_setup(app))  # takes seconds, and must not delay the start
    yield
    check.cancel()
    await _stop_all(list(app.state.users.values()))


def create_app(settings: Settings, assistant: Assistant | None = None) -> FastAPI:
    """Raises SecretError without a usable secret. Setup problems do not prevent the start: /status shows them."""
    secret = check_secret(settings.web_jwt_secret)
    app = FastAPI(
        dependencies=[Depends(_current_user)],
        lifespan=_lifespan,
        openapi_url=None,  # also turns off /docs and /redoc
        redirect_slashes=False,
        # On by default, and it exports the texts of errors.
        telemetry=dict.fromkeys(("tracing", "metrics", "logs", "operation_spans", "auto_configure"), False),
    )
    app.state.secret = secret
    app.state.assistant = assistant or Assistant(settings)
    app.state.setup = None
    app.state.users = {}
    app.include_router(router)
    app.router.routes.append(Route("/health", _health))  # a plain route, so without the identity check
    app.add_exception_handler(HTTPException, _on_http_error)
    app.add_exception_handler(IdentityError, _on_no_identity)
    app.add_exception_handler(RequestValidationError, _on_invalid)
    app.add_exception_handler(sqlite3.Error, _on_storage_error)
    app.add_middleware(_Outermost)
    return app


async def _serve(app: FastAPI, exit_now: Callable[[int], None] | None) -> int:
    """`exit_now`: see `_close` in cli.py."""
    # log_config=None: uvicorn logs to our file and not to the screen.
    config = uvicorn.Config(
        app, HOST, PORT, access_log=False, log_config=None, timeout_graceful_shutdown=_STREAMS_S
    )
    code = 0
    try:
        await uvicorn.Server(config).serve()
    except SystemExit:  # uvicorn has only logged the reason
        print(f"The agent API could not start. Is another program using port {PORT}?")
        code = 1
    if exit_now:
        sys.stdout.flush()
        exit_now(code)
    return code


def main(*, exit_now: Callable[[int], None] | None = None) -> int:
    try:
        settings = load_settings()
    except Exception:  # its text may hold keys
        print("The settings could not be read. Check the .env file and your environment.")
        return 1
    _quiet_logging(settings)
    try:
        app = create_app(settings)
        print(f"Starting the agent API on http://{HOST}:{PORT}. Press Ctrl+C to stop it.", flush=True)
        return asyncio.run(_serve(app, exit_now))
    except SecretError as error:
        print(error)
    except KeyboardInterrupt:
        return 0
    except (sqlite3.Error, OSError) as error:
        logger.error("Storage failed: %s", type(error).__name__)
        print(STORAGE_TEXT)
    except Exception as error:
        logger.error("The program ended: %s", type(error).__name__)
        print(WRONG_TEXT)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(exit_now=os._exit))
