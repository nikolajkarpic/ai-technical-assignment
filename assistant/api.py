"""The web chat's way into the assistant: `python -m assistant.api`.

Checks who the user is and calls the service. It has no safety rule of its own. Everything runs on one event
loop, because the assistant is not thread-safe: use `async def` for every route and dependency.
"""

import asyncio
import itertools
import logging
import os
import secrets
import sqlite3
import sys
from collections.abc import AsyncIterator, Callable, Coroutine, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from typing import Annotated, Any

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Send

from assistant.cli import STORAGE_TEXT, WRONG_TEXT, _quiet_logging
from assistant.config import Settings, load_settings
from assistant.identity import IdentityError, SecretError, check_secret, verify_identity
from assistant.models import (
    ChatInfo,
    FailureReason,
    Rating,
    Report,
    ReportInfo,
    Scope,
    TonePreview,
    ToneVersion,
    ToneView,
    TurnResult,
)
from assistant.service import (
    _COMMENT_CHARS,
    BUSY_TEXT,
    CANCELLED_TEXT,
    FAILURE_TEXTS,
    STOPPED_TEXT,
    Assistant,
    Session,
    Setup,
    _decision,
)
from assistant.storage.store import Message as ChatMessage
from assistant.tone import PreviewUnavailable, ToneRefused
from assistant.tracing.trace import CODE_ALPHABET

logger = logging.getLogger("assistant.api")  # __name__ is "__main__" when run as a program

PORT = 8000
MAX_BODY_BYTES = 64 * 1024
_STREAMS_S = 2  # open event streams would otherwise hold up the shutdown for as long as a page is open
_STOP_S = 5  # for stopped questions to be recorded
_UNSEEN_S = 10  # for a page to connect, or to connect again, before a deletion list that nobody saw is cancelled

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
    task: asyncio.Task | None = None  # set as soon as the run exists
    events: list[ServerSentEvent] = field(default_factory=list)  # `result` comes once and last
    followers: int = 0  # open streams
    shown: bool = False  # a stream has sent `result`
    changed: asyncio.Event = field(default_factory=asyncio.Event)  # a new one after each event

    def add(self, name: str, **data: Any) -> None:
        self.events.append(ServerSentEvent(event=name, data=data))
        self.changed.set()
        self.changed = asyncio.Event()

    def close_list(self, outcome: TurnResult) -> None:
        """If its deletion list no longer waits, `result` becomes `outcome`: it is never offered again."""
        last = self.events[-1] if self.events else None
        if last is None or last.event != "result" or self.session._waiting is not None:
            return
        if (offered := last.data["result"]).pending_deletion is not None:
            outcome = outcome.model_copy(update={"saved_report_id": offered.saved_report_id, "offer": offered.offer})
            self.events[-1] = ServerSentEvent(event="result", data={**last.data, "result": outcome})

    async def answer(self, assistant: Assistant, turn: Coroutine[Any, Any, TurnResult]) -> None:
        """Gets the started `send` and not the text, which must not be kept once it is masked."""
        result = TurnResult(status="stopped", message=STOPPED_TEXT)  # if the task is cancelled at shutdown
        try:
            result = await turn
        except Exception as error:
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
            logger.error("A question failed: %s (Code: %s)", type(error).__name__, code)
            text = f"{FAILURE_TEXTS[FailureReason.internal_error]} (Code: {code})"
            result = TurnResult(status="failed", message=text, code=code)
        finally:
            # No await from here on: whoever sees the result can ask the next question.
            self.add("result", chat_id=self.session.chat_id, result=result)
            waiting = self.session._waiting
            if waiting is not None and not self.followers:  # the run can end before its page has connected
                asyncio.get_running_loop().call_later(_UNSEEN_S, self._cancel_unseen, assistant, waiting)

    def _cancel_unseen(self, assistant: Assistant, waiting: Any) -> None:
        # Only this list: `stop` would otherwise end a newer question of the same session.
        if not self.shown and self.session._waiting is waiting:
            assistant.stop(self.session)


class UserState:
    """One verified user: the current session and the last question."""

    def __init__(self, assistant: Assistant, scope: Scope):
        self.assistant = assistant
        self.session = assistant.start_for(scope)
        self.run: Run | None = None

    @property
    def busy(self) -> bool:
        return self.run is not None and not self.run.task.done()

    def cancel_deletion(self) -> None:
        if not self.busy:  # while a question runs, no deletion is waiting
            self.stop()

    def new_chat(self) -> None:
        self.cancel_deletion()
        self.session = self.assistant.start_for(self.session.scope)

    def ask(self, chat_id: int, text: str) -> bool:
        """Start a run, only if not `busy`. False: no such chat, or not the user's."""
        if chat_id != self.session.chat_id:
            if (opened := self.assistant.open_chat(self.session, chat_id)) is None:
                return False
            self.session = opened[0]
        if self.run is not None and self.run.session is not self.session:
            self.assistant.stop(self.run.session)  # its deletion list may still wait
        run = self.run = Run(secrets.token_hex(16), self.session)
        turn = self.assistant.send(
            run.session,
            text,
            lambda step: run.add("progress", text=step),
            on_message=lambda masked, hidden: run.add("message", text=masked, hidden=hidden),
        )
        run.task = asyncio.create_task(run.answer(self.assistant, turn))
        return True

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


async def _current_run(run_id: str, user: CurrentUser) -> Run:
    if user.run is None or user.run.run_id != run_id:
        raise HTTPException(404)
    return user.run


CurrentRun = Annotated[Run, Depends(_current_run)]


async def _chat_id(chat_id: int) -> int:
    if chat_id < 1:  # the store fails on numbers below the range of SQLite
        raise HTTPException(404)
    return chat_id


ChatId = Annotated[int, Depends(_chat_id)]


async def _followed_run(run: CurrentRun) -> AsyncIterator[Run]:
    """Counted here and not in the stream: this always ends with the request, a paused generator does not."""
    run.followers += 1
    try:
        yield run
    finally:
        run.followers -= 1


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
    setup, run = request.app.state.setup, user.run if user.busy else None
    return Status(
        checked=setup is not None,
        problems=setup.problems if setup else [],
        warnings=setup.warnings if setup else [],
        run=RunInfo(run_id=run.run_id, chat_id=run.session.chat_id) if run else None,
    )


@router.get("/chats")
async def chats(user: CurrentUser) -> list[ChatInfo]:
    return user.assistant.list_chats(user.session)


class NewChat(BaseModel):
    chat_id: int


@router.post("/chats")
async def new_chat(user: CurrentUser) -> NewChat:
    user.new_chat()
    return NewChat(chat_id=user.session.chat_id)


class OpenedChat(ChatInfo):
    messages: list[ChatMessage]


@router.post("/chats/{chat_id}/open")
async def open_chat(chat_id: ChatId, user: CurrentUser) -> OpenedChat:
    """Only shows it: the core's `open_chat` could stop the question. `ask` calls that when the user goes on."""
    if user.assistant.read_chat(user.session, chat_id) is None:
        raise HTTPException(404)
    user.cancel_deletion()
    chat, messages = user.assistant.read_chat(user.session, chat_id)  # again, now with the cancellation
    return OpenedChat(**chat.model_dump(), messages=messages)


class Question(BaseModel):
    text: str  # its length and content are checked by the core


@router.post("/chats/{chat_id}/messages", status_code=202, response_model=RunInfo)
async def ask(chat_id: ChatId, question: Question, user: CurrentUser) -> RunInfo | JSONResponse:
    # No await in here: of two requests at the same moment, the second one must see the run of the first.
    if user.busy:
        info = RunInfo(run_id=user.run.run_id, chat_id=user.run.session.chat_id)
        return JSONResponse({"message": BUSY_TEXT, **info.model_dump()}, 409)
    if not user.ask(chat_id, question.text):
        raise HTTPException(404)
    return RunInfo(run_id=user.run.run_id, chat_id=user.run.session.chat_id)


@router.get("/runs/{run_id}/events", response_class=EventSourceResponse)
async def events(run: Annotated[Run, Depends(_followed_run)]) -> AsyncIterator[ServerSentEvent]:
    """All events from the first one on. Closing the stream does not stop the run."""
    for number in itertools.count():
        while number == len(run.events):
            await run.changed.wait()
        run.close_list(TurnResult(status="ok", message=CANCELLED_TEXT))
        event = run.events[number]
        run.shown = run.shown or event.event == "result"
        yield event
        if event.event == "result":
            return


class Stopped(BaseModel):
    stopped: bool  # false: the answer was already there


@router.post("/runs/{run_id}/stop")
async def stop(run: CurrentRun, user: CurrentUser) -> Stopped:
    # Without the first check, the core would cancel a deletion list that the finished run left waiting.
    return Stopped(stopped=not run.task.done() and user.assistant.stop(run.session))


class Answer(BaseModel):
    answer: str = Field(pattern=r"^(yes|no|[0-9]{1,6})$")  # so it can never be a chat message


@router.post("/deletions/{request_id}")
async def answer_deletion(request_id: int, body: Answer, user: CurrentUser) -> TurnResult:
    session, answer = user.run.session if user.run else user.session, body.answer
    waiting = session._waiting
    if waiting and waiting.request.request_id == request_id and _decision(answer, waiting.request) is None:
        # A wrong number, which the core would take for a chat message. For a long list, its reply to a plain "yes"
        # fits: the list still waits for the number. For a short list, "yes" would delete.
        if not waiting.request.needs_number:
            raise HTTPException(422)
        answer = "yes"
    result = await user.assistant.confirm(session, request_id, answer)
    if user.run:
        user.run.close_list(result)
    return result


@router.get("/reports")
async def reports(user: CurrentUser) -> list[ReportInfo]:
    return user.assistant.list_reports(user.session)


@router.get("/reports/{report_id}")
async def report(report_id: int, user: CurrentUser) -> Report:
    if (found := user.assistant.open_report(user.session, report_id)) is None:
        raise HTTPException(404)
    return found


class Rated(BaseModel):
    rating: Rating | None


class NewRating(Rated):  # `rating` is required, so that an empty body does not remove one
    comment: str = Field("", max_length=_COMMENT_CHARS)


@router.post("/answers/{answer_id}/rating")
async def rate(answer_id: str, body: NewRating, user: CurrentUser) -> Rated:
    """Only stores it: a running question goes on, and a waiting deletion still waits."""
    if not await user.assistant.rate(user.session, answer_id, body.rating, body.comment):
        raise HTTPException(404)
    return Rated(rating=body.rating)


@contextmanager
def _company_right() -> Iterator[None]:
    """The core's refusal as 403. One with an `errno` comes from the operating system and stays an error."""
    try:
        yield
    except PermissionError as error:
        if error.errno is not None:
            raise
        raise HTTPException(403, str(error)) from None


@router.get("/tone")
async def tone(user: CurrentUser) -> ToneView:
    return user.assistant.tones(user.session)


class NewTone(BaseModel):
    text: str | None  # required, so that an empty body does not remove a tone. The core checks it.


@router.post("/tone/personal")
async def set_personal_tone(body: NewTone, user: CurrentUser) -> ToneView:
    """Only the user of the token. A running question goes on."""
    return await user.assistant.set_personal_tone(user.session, body.text)


@router.post("/tone/company")
async def set_company_tone(body: NewTone, user: CurrentUser) -> ToneView:
    """A running question goes on, and a waiting deletion still waits."""
    with _company_right():
        return await user.assistant.set_company_tone(user.session, body.text)


@router.get("/tone/company/versions")
async def company_tone_versions(user: CurrentUser) -> list[ToneVersion]:
    with _company_right():
        return user.assistant.company_tone_versions(user.session)


class Restored(BaseModel):
    version: int


@router.post("/tone/company/restore")
async def restore_company_tone(body: Restored, user: CurrentUser) -> ToneView:
    with _company_right():
        view = await user.assistant.restore_company_tone(user.session, body.version)
    if view is None:
        raise HTTPException(404)
    return view


class Previewed(BaseModel):
    text: str  # the core checks it


async def _gone(request: Request) -> None:
    """Returns when the client has left. Only after the body has been read."""
    while (await request.receive())["type"] != "http.disconnect":
        pass


@router.post("/tone/preview", response_model=TonePreview)
async def preview_tone(body: Previewed, request: Request, user: CurrentUser) -> TonePreview | Response:
    """For everyone. If the client leaves, the model calls are stopped: FastAPI does not do that by itself."""
    preview = asyncio.create_task(user.assistant.preview_tone(user.session, body.text))
    gone = asyncio.create_task(_gone(request))
    try:
        await asyncio.wait((preview, gone), return_when=asyncio.FIRST_COMPLETED)
        return preview.result() if preview.done() else Response(status_code=499)  # nobody reads this one
    finally:
        gone.cancel()
        preview.cancel()  # does nothing if it has finished
        await asyncio.wait((preview, gone))  # until the calls have ended


async def _health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


# Errors


def _error(code: int, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"message": ERROR_TEXTS.get(code, WRONG_TEXT)}, code, headers)


async def _on_http_error(request: Request, error: HTTPException) -> JSONResponse:
    if error.status_code == 403:  # only from `_company_right`, with the core's sentence
        return JSONResponse({"message": error.detail}, 403)
    return _error(error.status_code, error.headers)


async def _on_no_identity(request: Request, error: IdentityError) -> JSONResponse:
    return _error(401, {"WWW-Authenticate": "Bearer"})


async def _on_invalid(request: Request, error: RequestValidationError) -> JSONResponse:
    return _error(422)  # the error holds the input


async def _on_tone_refused(request: Request, error: ToneRefused) -> JSONResponse:
    return JSONResponse({"message": str(error)}, 422)  # the sentence never holds the text


async def _on_no_preview(request: Request, error: PreviewUnavailable) -> JSONResponse:
    return JSONResponse({"message": str(error)}, 503)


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
    await asyncio.to_thread(app.state.assistant.close)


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
    app.add_exception_handler(ToneRefused, _on_tone_refused)
    app.add_exception_handler(PreviewUnavailable, _on_no_preview)
    app.add_exception_handler(sqlite3.Error, _on_storage_error)
    app.add_middleware(_Outermost)
    return app


async def _serve(app: FastAPI, host: str, exit_now: Callable[[int], None] | None) -> int:
    """`exit_now`: see `_run` in cli.py."""
    # log_config=None: uvicorn logs to our file and not to the screen.
    config = uvicorn.Config(
        app, host, PORT, access_log=False, log_config=None, timeout_graceful_shutdown=_STREAMS_S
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
        print(f"Starting the agent API on http://{settings.api_host}:{PORT}. Press Ctrl+C to stop it.", flush=True)
        return asyncio.run(_serve(app, settings.api_host, exit_now))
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
