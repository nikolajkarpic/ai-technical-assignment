"""The only way into the assistant, for the CLI now and the API later. All safety rules are applied in here.

Every message takes the same steps: block check, length check, masking, safety check, agent, output check,
storage, trace. A step that cannot run ends the turn. The answer to a deletion list is read here, by code: only
`confirm` deletes reports.
"""

import asyncio
import logging
import os
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from pydantic_ai import capture_run_messages
from pydantic_ai.exceptions import ContentFilterError
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models import Model

from assistant.agent import (
    NOT_SHOWN_TEXT,
    REPLY_TOOL,
    Deps,
    Outcome,
    close_deletion,
    record_attempts,
    record_responses,
    run_analyst,
    title_for_model,
)
from assistant.config import Settings, export_google_env, list_executives, load_scope
from assistant.data.warehouse import DatabaseDown, Warehouse
from assistant.golden.bucket import Bucket, Search
from assistant.llm.models import NoModelAvailable, build_model, check_keys, classify_error
from assistant.memory import MemoryRefused, check_item
from assistant.models import (
    ChatInfo,
    FailureReason,
    GateResult,
    Label,
    MemoryItem,
    PREVIEW_STEP,
    PendingDeletion,
    Preferences,
    Rating,
    Reply,
    Report,
    ReportInfo,
    Scope,
    Step,
    Tone,
    TonePreview,
    ToneVersion,
    ToneView,
    TurnRecord,
    TurnResult,
    TurnStatus,
)
from assistant.safety import gate
from assistant.safety.blocks import Blocks
from assistant.safety.gate import MAX_RECENT, GateUnavailable
from assistant.safety.masking import Masker, _clean, mask_patterns
from assistant.storage.store import Message, Store
from assistant.tone import EXAMPLE, PreviewUnavailable, check_tone, lost_figures, rewrite_example
from assistant.tracing.export import build_sender
from assistant.tracing.trace import CUT_MARK, TurnRecorder, read_records, write_record

logger = logging.getLogger(__name__)

NOT_PROCESSED = "[not processed]"  # recorded instead of a message that was never masked
_GRACE_S = 5  # the agent keeps to the turn limit itself; this one is for anything that hangs
# Per model. The slowest answer in our traces took 17 seconds, and several hanging models must fit into the query
# phase together.
_MAIN_REQUEST_S = 20
# Per model and for the whole check: a hanging first model leaves time for the next one.
_GATE_REQUEST_S = 12
_GATE_S = 30
# The same for a tone preview.
_PREVIEW_REQUEST_S = 12
_PREVIEW_S = 25
# One for the process: the word lists are shared, and a stopped turn may still be masking in its thread when
# the next message of the same session comes.
_mask_lock = threading.Lock()
_TITLE_CHARS = 60
_REPORT_TITLE_CHARS = 120
_COMMENT_CHARS = 1000

BUSY_TEXT = "I am still working on your last question. Wait for the answer, or stop it first."
EMPTY_TEXT = "Please type a question, for example: How much did we sell last month?"
STOPPED_TEXT = "Stopped. You can ask your next question."
UNCHECKED_TEXT = "Your message could not be checked for safety, so it went no further. Please try again in a minute."
REPHRASE_TEXT = "Your message could not be checked for safety, so it went no further. Please ask it in other words."
MEMORY_DOWN_TEXT = "Your saved notes and definitions could not be read, so they were not used here."
OFF_TOPIC_TEXT = (
    "That is outside what I can help with. I can answer questions about your sales, customers and products, write "
    "reports and work with your saved ones. For example: How much did we sell last month?"
)
REFUSED_TEXT = "I cannot help with that request. You can ask me about your sales, customers, products and reports."
# What the agent sees of a refused message, so that it can answer "why not?"
REFUSED_MESSAGE = (
    "(The user sent a message that the assistant did not process, because it is outside its scope or against its "
    "rules.)"
)
SETUP_TEXT = "The assistant is not fully set up yet, so it cannot answer. Restart it to see what is missing."
NOT_SAVED_TEXT = "This report could not be saved. Copy it if you need it, or ask me to save it again."
CANCELLED_TEXT = "Cancelled. Nothing was deleted."
NOT_WAITING_TEXT = "This deletion request is no longer open, so nothing more was deleted."
ALREADY_GONE_TEXT = "These reports no longer exist, so there is nothing to delete."
NOT_DELETED_TEXT = "Something went wrong. Check your list of saved reports to see whether they were deleted."
OFFER_TEXTS = {
    "table": "You often ask for tables. Should I always use them? Just say yes.",
    "bullets": "You often ask for bullet points. Should I always use them? Just say yes.",
    "text": "You often ask for plain text. Should I always use it? Just say yes.",
    "short": "You often ask for short answers. Should I always keep them short? Just say yes.",
    "standard": "You often ask for answers of normal length. Should I always write them like that? Just say yes.",
    "detailed": "You often ask for detailed answers. Should I always give them? Just say yes.",
}
_YES = {"yes", "y", "yes please"}
_NO = {"", "no", "n", "no thanks", "no thank you", "cancel"}  # "": just Enter
FAILURE_TEXTS = {
    FailureReason.model_down: "The AI service is not available right now. Please try again in a few minutes.",
    FailureReason.database_down: (
        "The sales data cannot be reached right now. Please try again in a few minutes. You can still read "
        "your saved reports and earlier chats."
    ),
    FailureReason.limit_reached: (
        "This question took too long, so it was ended. Try a shorter period or a more specific question."
    ),
    FailureReason.internal_error: (
        "Something went wrong on our side. Please try again. If it happens again, pass on this code."
    ),
}
_NO_DATA_TEXT = "Until it works again, questions about the data cannot be answered."
_LOGIN_HELP = (
    "Run `gcloud auth application-default login`, or set GOOGLE_APPLICATION_CREDENTIALS in the .env file to the "
    "path of a key file."
)
_DOCKER_AGAIN = "Then run `docker compose down` and `docker compose up`."


def _login_help(settings: Settings) -> str:
    if not (path := settings.google_login_file):
        return _LOGIN_HELP
    if os.path.isdir(settings.google_application_credentials or ""):  # Docker Desktop does that if the file is missing
        return (
            f"There was no login file at {path}, so Docker created an empty folder there. Run `docker compose down`, "
            f"delete that folder, and then: {_LOGIN_HELP} {_DOCKER_AGAIN}"
        )
    return f"{_LOGIN_HELP} {_DOCKER_AGAIN}"


def _clock() -> datetime:  # tests replace it
    return datetime.now(UTC)


@dataclass
class Setup:
    """What `check_setup` found, in plain language, with what to do about it."""

    problems: list[str] = field(default_factory=list)  # the assistant cannot be used
    warnings: list[str] = field(default_factory=list)  # it can, but something does not work


class Session:
    """One user in one chat. Created only by `Assistant.start`."""

    def __init__(self, scope: Scope, chat_id: int):
        self._scope = scope
        self._chat_id = chat_id
        self._masker = Masker()
        self._task: asyncio.Task | None = None
        self._stopping = False
        self._waiting: _Waiting | None = None

    @property
    def scope(self) -> Scope:
        return self._scope

    @property
    def chat_id(self) -> int:
        return self._chat_id

    def __repr__(self) -> str:
        return f"Session(user_id={self._scope.user_id!r}, chat_id={self._chat_id})"


@dataclass
class _Waiting:
    """A deletion that waits for the user's answer. Only this session can confirm it."""

    request: PendingDeletion
    messages: list[ModelMessage]  # of the turn that asked, with the call still open
    listed: str


class _End(Exception):
    """Ends a turn with a fixed text. May be raised in any step."""

    def __init__(self, status: TurnStatus, text: str, failure: FailureReason | None = None):
        super().__init__(status)
        self.status, self.text, self.failure = status, text, failure


def _failed(failure: FailureReason) -> _End:
    return _End("failed", FAILURE_TEXTS[failure], failure)


def _failed_by(error: BaseException) -> _End:
    reason = classify_error(error)
    if reason == FailureReason.internal_error:  # a wrong key or model name: trying again does not help
        return _End("failed", SETUP_TEXT, reason)
    return _failed(reason or FailureReason.internal_error)


def _unchecked(cause: BaseException | None) -> _End:
    """The safety check gave no result. No cause: its result was not usable."""
    if cause is None or isinstance(cause, ContentFilterError):
        return _End("failed", REPHRASE_TEXT, FailureReason.internal_error)
    if classify_error(cause) == FailureReason.internal_error:
        return _failed_by(cause)
    return _End("failed", UNCHECKED_TEXT, FailureReason.model_down)


@dataclass
class _Turn:
    recorder: TurnRecorder
    on_progress: Callable[[str], None]
    on_message: Callable[[str, bool], None]
    started: float = field(default_factory=time.monotonic)
    message: str | None = None  # masked. None: masking has not succeeded, so nothing of it may be kept
    label: Label | None = None
    deps: Deps | None = None
    history: list[ModelMessage] | None = None  # for a turn that ends with a fixed text

    @property
    def saved(self) -> list:
        return self.deps.saved if self.deps else []


@contextmanager
def _step(turn: _Turn, kind: str, name: str) -> Iterator[Step]:
    """A trace step that keeps only the type of an error, because its text may hold what the user typed."""
    step = None
    try:
        with turn.recorder.step(kind, name) as step:
            yield step
    except Exception as error:
        step.error = None if isinstance(error, _End) else type(error).__name__
        raise


def _ignore(*args) -> None:
    pass


def _careful(callback: Callable[..., None]) -> Callable[..., None]:
    def show(*args) -> None:
        try:
            callback(*args)
        except Exception as error:
            logger.warning("Showing progress or a message failed: %s", type(error).__name__)

    return show


def _shorten(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _as_text(reply: Reply) -> str:
    """Everything the user sees of a reply, for the stored chat and the trace."""
    parts = [
        f"# {reply.title}" if reply.title else "",
        reply.text,
        "\n".join(f"- {choice}" for choice in reply.choices),
        f"Missing: {reply.missing}" if reply.missing else "",
    ]
    return "\n\n".join(part for part in parts if part)


def _count(number: int) -> str:
    return f"{number} report{'' if number == 1 else 's'}"


def _ids(reports: list[ReportInfo]) -> str:
    return ", ".join(str(report.report_id) for report in reports)


def _listed(waiting: PendingDeletion, masker: Masker, hidden: set[int]) -> str:
    """For the chat, which models read. In the order the user saw, so that "the first one" has a meaning."""
    return "\n".join(
        f"{position}. report number {report.report_id}: {title_for_model(masker, report, hidden)}"
        for position, report in enumerate(waiting.reports, 1)
    )


def _decision(answer: str, waiting: PendingDeletion) -> str | None:
    """What a reply to the list clearly says: "yes", "no", "number" (yes, but the number is needed), or nothing."""
    words = re.sub(r"[\s,.!]+", " ", answer).strip().casefold()
    if words in _NO:
        return "no"
    if waiting.needs_number:
        # Not `words`: "1,2" is not 12.
        if answer.strip().rstrip(".!") == str(len(waiting.reports)):
            return "yes"
        return "number" if words in _YES else None
    return "yes" if words in _YES else None


def _trace_deletion(recorder: TurnRecorder, request: PendingDeletion, result: str, reports: list[ReportInfo]) -> None:
    numbers = [report.report_id for report in reports]
    recorder.add_step("tool", "deletion request", request_id=request.request_id, result=result, report_ids=numbers)


def _has_private(masker: Masker, texts: list[str | None]) -> bool:
    return any(masker.find_private(text) for text in texts if text)


def _with_offer(messages: list[ModelMessage], offer: str) -> list[ModelMessage]:
    """The turn with the offer below its answer, so that the agent understands a later "yes"."""
    last = messages[-1]
    if isinstance(last, ModelResponse):  # the answer came as plain text
        return [*messages[:-1], replace(last, parts=[*last.parts, TextPart(offer)])]
    for part in last.parts:
        if isinstance(part, ToolReturnPart) and part.tool_name == REPLY_TOOL:
            part.content = (
                f'{part.content} Below the reply, the system asked the user: "{offer}" This is not part of the reply, '
                "so never save it in a report. If the user agrees, call set_preference with lasting true."
            )
    return messages


def _history_json(messages: list[ModelMessage], masker: Masker) -> str | None:
    """The turn as later turns see it. None if the model put private data into a tool call."""
    calls = [part for message in messages for part in message.parts if isinstance(part, ToolCallPart)]
    if _has_private(masker, [str(value) for call in calls for value in call.args_as_dict().values()]):
        logger.warning("A turn was left out of the history: private data in a tool call")
        return None
    return ModelMessagesTypeAdapter.dump_json(messages).decode()


def _had_definitions(record: TurnRecord) -> bool:
    """Whether the user had a personal definition in this turn, or that is not known."""
    return any(item.startswith(("definition", "not readable")) for item in record.memory) or any(
        step.name == "remember" and step.detail.get("kind_of_item") == "definition" and "item" in step.detail
        for step in record.steps
    )


class Assistant:
    """One per process. All its methods belong on one event loop: `stop` is not safe from another thread."""

    def __init__(
        self,
        settings: Settings,
        *,
        runner=None,
        main_model: Model | None = None,
        gate_model: Model | None = None,
    ):
        self._settings = settings
        self._sender = build_sender(settings)
        self._store = Store(settings.database_path)
        self._blocks = Blocks(self._store, settings)
        self._runner = runner
        self._warehouse: Warehouse | None = None  # see _connect
        self._bucket = Bucket(settings)
        self._rating_lock = asyncio.Lock()
        self._model_problems: list[str] = []
        self._main_model = main_model or self._build_model(settings.main_models, _MAIN_REQUEST_S)
        self._gate_model = gate_model or self._build_model(settings.gate_models, _GATE_REQUEST_S)
        self._preview_model = main_model or self._build_model(settings.main_models, _PREVIEW_REQUEST_S)

    def close(self) -> None:
        """Send the last traces. Takes at most 3 seconds."""
        if self._sender:
            self._sender.close()

    def _build_model(self, names: list[str], request_timeout_s: float) -> Model | None:
        try:
            return build_model(names, self._settings, request_timeout_s)
        except (NoModelAvailable, ValueError) as error:  # ValueError: a model name we do not know
            if str(error) not in self._model_problems:
                self._model_problems.append(str(error))
            return None

    async def _connect(self) -> Warehouse:
        """Built on first use and not in the constructor: without a Google login this fails, and it can take seconds."""

        def build() -> Warehouse:
            runner = self._runner
            if runner is None:
                # Not at the top: the warehouse module must first keep the runner's raw error texts out of the log.
                from bigquery_runner import BigQueryRunner

                export_google_env(self._settings)
                runner = BigQueryRunner(project_id=self._settings.google_cloud_project or None)
            return Warehouse(runner, self._settings, mask_patterns)

        if self._warehouse is None:
            self._warehouse = await asyncio.to_thread(build)
        return self._warehouse

    # Setup and sessions

    async def check_setup(self) -> Setup:
        """Without problems, the assistant can start."""
        problems, warnings = list(self._model_problems), list(self._bucket.problems)
        if not problems:
            try:
                warnings += await check_keys(self._settings)
            except NoModelAvailable as error:
                problems += error.args
        if not self._settings.google_cloud_project:
            problems.append("No Google Cloud project is set. Set GOOGLE_CLOUD_PROJECT in the .env file.")
        else:
            try:
                await (await self._connect()).check_connection()
            except DatabaseDown as error:
                text = str(error)
                if "login is missing" in text:
                    problems.append(f"{text} {_login_help(self._settings)}")
                elif "GOOGLE_CLOUD_PROJECT" in text:  # names what to correct
                    problems.append(text)
                else:
                    warnings.append(f"{text} {_NO_DATA_TEXT}")
            except Exception as error:
                logger.error("Connecting to BigQuery failed: %s", type(error).__name__)
                problems.append(f"Google Cloud could not be used with the current login. {_login_help(self._settings)}")
        try:
            # The first use loads the word lists.
            await self._mask(Masker(), "ready")
        except Exception as error:
            logger.error("Loading the word lists failed: %s", type(error).__name__)
            problems.append(
                "The word lists that hide private data could not be loaded. Download the project again."
            )
        if not self.executives():
            problems.append("No demo executive with access was found. Check the executives.toml file.")
        return Setup(problems, warnings)

    @staticmethod
    async def _mask(masker: Masker, text: str) -> str:
        """In a thread, because a long text takes a while. A stopped turn drops the result."""

        def mask() -> str:  # a closure, so that the text is in no argument list that asyncio could log
            with _mask_lock:
                return masker.mask(text)

        return await asyncio.to_thread(mask)

    def executives(self) -> list[Scope]:
        return [scope for scope in list_executives(self._settings) if scope.has_access]

    def start(self, user_id: str) -> Session:
        return self.start_for(load_scope(user_id, self._settings))

    def start_for(self, scope: Scope) -> Session:
        """As `start`, with a scope from a verified token. Raises LookupError if it gives no access."""
        if not scope.has_access:
            raise LookupError("unknown user, or a user without access")
        self._store.cancel_pending(scope.user_id)
        return Session(scope, self._store.create_chat(scope).chat_id)

    # Saved reports, without a model and also while the user is blocked

    def list_reports(self, session: Session) -> list[ReportInfo]:
        """The user's own reports, newest first. Raises sqlite3.Error if they cannot be read."""
        return self._store.list_reports(session.scope.user_id, limit=-1)  # all

    def open_report(self, session: Session, report_id: int) -> Report | None:
        """None: no such report, or not the user's. Raises sqlite3.Error if it cannot be read."""
        return self._store.get_report(session.scope.user_id, report_id)

    # Earlier chats, without a model and also while the user is blocked

    def list_chats(self, session: Session) -> list[ChatInfo]:
        """The user's own chats, last used first. Raises sqlite3.Error if they cannot be read."""
        return self._store.list_chats(session.scope.user_id, limit=-1)  # all

    def read_chat(self, session: Session, chat_id: int) -> tuple[ChatInfo, list[Message]] | None:
        """A chat and its messages. None: no such chat, or not the user's. Raises sqlite3.Error if it cannot be read.

        Changes nothing: a running question goes on, and a waiting deletion still waits.
        """
        user_id = session.scope.user_id
        chat = self._store.get_chat(user_id, chat_id)
        return None if chat is None else (chat, self._store.list_messages(user_id, chat_id))

    def open_chat(self, session: Session, chat_id: int) -> tuple[Session, list[Message]] | None:
        """A session that goes on with an earlier chat, and its messages. None: no such chat, or not the user's.

        If the user's brands have changed since, the session is in a new chat, because the old answers must not
        reach the model. Cancels a waiting deletion. Raises sqlite3.Error if the chat cannot be read.
        """
        if (found := self.read_chat(session, chat_id)) is None:
            return None
        user_id, messages = session.scope.user_id, found[1]
        if not self._store.same_brands(session.scope, chat_id):
            chat_id = self._store.create_chat(session.scope).chat_id
        self.stop(session)
        self._store.cancel_pending(user_id)
        opened = Session(session.scope, chat_id)
        for message in messages:
            opened._masker.keep_numbers(message.text)
        return opened, messages

    # Tones, without a model, and also while the user is blocked or a question runs

    def tones(self, session: Session) -> ToneView:
        """The tones that concern the user. Raises sqlite3.Error if they cannot be read."""
        personal, company = self._store.get_tones(session.scope.user_id)
        return ToneView(personal=personal, company=company, can_change_company=session.scope.all_brands)

    async def set_personal_tone(self, session: Session, text: str | None) -> ToneView:
        """The user's own tone, for all of their chats. None removes it.

        Raises ToneRefused for a text that is not accepted, and sqlite3.Error if it cannot be saved.
        """
        if text is not None:
            text = await self._check_tone(text)
        self._store.set_personal_tone(session.scope.user_id, text)
        return self.tones(session)

    async def set_company_tone(self, session: Session, text: str | None) -> ToneView:
        """A new live company-wide tone. None goes back to the built-in one.

        Raises PermissionError without the right, ToneRefused for a text that is not accepted, and sqlite3.Error
        if it cannot be saved.
        """
        self._require_company_right(session)
        if text is not None:
            text = await self._check_tone(text)
        self._store.add_company_tone(session.scope.user_id, text)
        return self.tones(session)

    def company_tone_versions(self, session: Session) -> list[ToneVersion]:
        """Every change of the company-wide tone, newest first.

        Raises PermissionError without the right, and sqlite3.Error if they cannot be read.
        """
        self._require_company_right(session)
        return self._store.list_company_tones()

    async def restore_company_tone(self, session: Session, version: int) -> ToneView | None:
        """An earlier company-wide tone, live again as a new version. None: there is no such version.

        Raises as set_company_tone does: an old text has to pass today's check.
        """
        self._require_company_right(session)
        found = next((v for v in self._store.list_company_tones() if v.version == version), None)
        if found is None:
            return None
        if found.text is not None:
            await self._check_tone(found.text)
        self._store.restore_company_tone(session.scope.user_id, version)
        return self.tones(session)

    async def preview_tone(self, session: Session, text: str) -> TonePreview:
        """A made-up example in the user's tone and in the new one. Saves nothing and leaves the chat alone.

        Raises ToneRefused for a text that is not accepted, and PreviewUnavailable for everything else.
        """
        text = await self._check_tone(text)
        preview = None
        try:
            preview = await self._preview(session, text)
        except Exception as error:
            logger.error("A tone preview failed: %s", type(error).__name__)
        if preview is None:  # raised out here, so that no error with a text is chained to it
            raise PreviewUnavailable
        return preview

    async def _preview(self, session: Session, text: str) -> TonePreview:
        turn = self._new_turn(session, _ignore)
        turn.recorder.set_message("Tone preview")  # neither tone nor result goes into the trace
        status, failure = "failed", FailureReason.internal_error
        try:
            with _step(turn, PREVIEW_STEP, "tone preview"):
                if self._blocked(session):
                    status, failure = "refused", FailureReason.blocked
                    raise PreviewUnavailable
                if self._preview_model is None:
                    raise PreviewUnavailable
                current = await self._tone(session, turn.recorder)

                async def rewrite(tone: str) -> str:
                    with capture_run_messages() as messages:  # a rejected result costs money too
                        try:
                            return await rewrite_example(tone, self._preview_model, _PREVIEW_S)
                        except Exception as error:
                            record_attempts(turn.recorder, getattr(error, "attempts", None))
                            raise
                        finally:
                            record_responses(turn.recorder, messages)

                # A task group, so that a failed or cancelled preview leaves no call running.
                async with asyncio.timeout(_PREVIEW_S), asyncio.TaskGroup() as group:
                    old = group.create_task(rewrite(current.text)) if current else None
                    new = group.create_task(rewrite(text))
                preview = TonePreview(current=old.result() if old else EXAMPLE, new=new.result())
                # Not the current tone: one that writes numbers as words must not stop the preview of its successor.
                if lost_figures(preview.new) or _has_private(session._masker, [preview.current, preview.new]):
                    raise PreviewUnavailable
                status, failure = "ok", None
                return preview
        except asyncio.CancelledError:
            status, failure = "stopped", FailureReason.stopped
            raise
        except Exception as error:
            if status == "failed":
                errors = error.exceptions if isinstance(error, ExceptionGroup) else [error]
                reasons = [classify_error(inner) for inner in errors]
                failure = next((reason for reason in reasons if reason), FailureReason.internal_error)
            raise
        finally:
            self._write_trace(turn.recorder, status, failure, "")

    @staticmethod
    def _require_company_right(session: Session) -> None:
        if not session.scope.all_brands:
            logger.warning("Refused access to the company-wide tone by user %s", session.scope.user_id)
            raise PermissionError("Only someone with access to all brands can manage the company-wide tone.")

    @staticmethod
    async def _check_tone(text: str) -> str:
        def check() -> str:  # a closure, as in _mask
            return check_tone(text)

        return await asyncio.to_thread(check)

    # Ratings, without a model, and also while the user is blocked or a question runs

    async def rate(self, session: Session, answer_id: str, rating: Rating | None, comment: str = "") -> bool:
        """Rate one of the user's own answers, from any chat. None removes the rating and its comment.

        False: no such answer, not the user's, or it cannot be rated. Raises ValueError if the comment is too
        long, and sqlite3.Error if the rating cannot be stored, also because its comment could not be masked.
        """
        if len(comment) > _COMMENT_CHARS:
            raise ValueError(f"a comment can have at most {_COMMENT_CHARS:,} characters")
        user_id = session.scope.user_id
        async with self._rating_lock:  # in the order of the clicks: a removal must not overtake the rating
            if rating is None:
                return self._store.rate(user_id, answer_id, None)
            masked = await self._mask_comment(session._masker, comment)
            records = await asyncio.to_thread(read_records, self._settings.trace_path)
            record = next((r for r in records if r.turn_id == answer_id and r.user_id == user_id), None)
            if record is None:
                return self._store.rate(user_id, answer_id, rating, masked)
            # Only the question and the queries that worked may leave the record: the rest can hold figures of a brand.
            question = record.question or record.message  # the message if the safety check refused it
            queries = [s.detail["sql"] for s in record.steps if s.kind == "query" and s.error is None]
            whole = [sql for sql in dict.fromkeys(queries) if not sql.endswith(CUT_MARK)]
            if _had_definitions(record):  # one person's meaning must not become an example for everyone
                whole = []
            return self._store.rate(user_id, answer_id, rating, masked, record.code, question, whole)

    @staticmethod
    async def _mask_comment(masker: Masker, comment: str) -> str:
        """New names are found by a new masker: a false alarm that the session's masker learns would block later
        answers."""

        def mask() -> str:  # a closure, as in _mask
            text = comment.encode("utf-8", "replace").decode()  # half characters, which SQLite cannot store
            with _mask_lock:
                return Masker().mask(masker.mask_known(text))

        try:
            return await asyncio.to_thread(mask)
        except Exception as error:
            logger.error("Masking a comment failed: %s", type(error).__name__)
        raise sqlite3.OperationalError("the comment could not be masked")  # out here, without the error's text

    # One turn

    async def send(
        self,
        session: Session,
        text: str,
        on_progress: Callable[[str], None] = lambda text: None,
        *,
        on_message: Callable[[str, bool], None] = _ignore,
    ) -> TurnResult:
        """Answer one message. Failures come back as a result; only a cancellation from outside is raised.

        A deletion that still waits for an answer is cancelled first. `on_message` gets the masked message, and
        whether private data was replaced in it, before any model is called. It is not called without masking.
        """
        if session._task is not None:
            return TurnResult(status="refused", message=BUSY_TEXT)
        turn = self._new_turn(session, on_progress, on_message)
        if self._cancel_waiting(session, turn.recorder):
            turn.on_progress("Nothing was deleted")
        caller = asyncio.current_task()
        cancelled_before = caller.cancelling()
        session._stopping = False
        # Its own task, so that `stop` ends the turn and not the caller.
        session._task = asyncio.create_task(self._run(session, turn, text))
        del text  # from here on only _run has it, until it is masked
        try:
            async with asyncio.timeout(self._settings.turn_timeout_s + _GRACE_S):
                end = await session._task  # cancelling the caller also cancels this task
        except TimeoutError:
            end = _failed(FailureReason.limit_reached)
        except asyncio.CancelledError:
            end = None
        cancelled = caller.cancelling() > cancelled_before
        if end is None or session._stopping or cancelled:
            end = _End("stopped", STOPPED_TEXT, FailureReason.stopped)
        # No await from here on: neither a stop nor a cancellation can leave half a turn behind.
        try:
            result = self._finish(session, turn, end)
        finally:
            session._task = None
        if cancelled:
            raise asyncio.CancelledError
        return result

    @staticmethod
    def _new_turn(
        session: Session, on_progress: Callable[[str], None], on_message: Callable[[str, bool], None] = _ignore
    ) -> _Turn:
        def mask(text: str) -> str:
            """Also the names this user has typed, which a database error could repeat."""
            return session._masker.mask_known(mask_patterns(text))

        recorder = TurnRecorder(
            chat_id=session.chat_id, user_id=session.scope.user_id, message=NOT_PROCESSED, mask=mask
        )
        return _Turn(recorder, _careful(on_progress), _careful(on_message))

    def stop(self, session: Session) -> bool:
        """End the running turn, or cancel a waiting deletion.

        True: `send` returns "stopped", or the deletion was cancelled. False: nothing runs or waits, or the
        answer is ready.
        """
        if session._task is None and session._waiting is not None:
            recorder = self._new_turn(session, lambda text: None).recorder
            self._cancel_waiting(session, recorder)
            self._write_trace(recorder, "stopped", FailureReason.stopped, CANCELLED_TEXT)
            return True
        if session._task is None or session._task.done():
            return False
        if not session._stopping:
            session._stopping = True
            session._task.cancel()
        return True

    async def _run(self, session: Session, turn: _Turn, text: str) -> Outcome | _End:
        try:
            await self._accept(session, turn, text)
            del text
            return await self._ask(session, turn)
        except _End as end:
            return end
        except GateUnavailable as error:
            return _unchecked(error.__cause__)
        except Exception as error:
            logger.error("A turn failed: %s", type(error).__name__)
            return _failed_by(error)

    async def _accept(self, session: Session, turn: _Turn, text: str) -> None:
        """Everything that needs no model. Afterwards `turn.message` is the only copy of the message."""
        if reason := self._blocked(session):
            raise _End("refused", reason, FailureReason.blocked)
        text, limit = text.strip(), self._settings.max_message_chars
        if not text:
            raise _End("refused", EMPTY_TEXT)
        if len(text) > limit:
            raise _End(
                "refused",
                f"Your message has {len(text):,} characters and the limit is {limit:,}. Please shorten it.",
            )
        with _step(turn, "mask", "message"):
            turn.message = await self._mask(session._masker, text)
        turn.recorder.set_message(turn.message)
        # The masker also cleans the text up, which is not a replacement.
        turn.on_message(turn.message, turn.message != _clean(text))

    async def _ask(self, session: Session, turn: _Turn) -> Outcome:
        if self._main_model is None or self._gate_model is None:
            raise _End("failed", SETUP_TEXT, FailureReason.internal_error)
        turn.on_progress("Checking your question")
        question = await self._check(session, turn)
        turn.recorder.set(question=question)
        search = await self._find_examples(turn, question)
        try:
            warehouse = await self._connect()
        except Exception as error:
            logger.error("Connecting to BigQuery failed: %s", type(error).__name__)
            raise _failed(FailureReason.database_down) from None
        turn.deps = Deps(
            scope=session.scope,
            chat_id=session.chat_id,
            settings=self._settings,
            warehouse=warehouse,
            store=self._store,
            masker=session._masker,
            recorder=turn.recorder,
            on_progress=turn.on_progress,
            deadline=turn.started + self._settings.query_phase_s,
            examples=[match.trio for match in search.matches],
            preferences=self._preferences(session),
            tone=await self._tone(session, turn.recorder),
            **await self._memory(session, turn.recorder),
        )
        try:
            outcome = await run_analyst(question, self._history(session), turn.deps, self._main_model)
        finally:
            self._record_gap(turn, question, search)
        if outcome.to_delete:
            return outcome
        reply = outcome.reply
        if outcome.failure == FailureReason.internal_error:
            raise _End("failed", reply.text, outcome.failure)
        # run_analyst has checked this already. This is the last safety net before anything is shown or kept.
        if _has_private(session._masker, [reply.text, reply.title, reply.missing, *reply.choices]):
            logger.error("Private data in a finished reply")
            raise _End("failed", NOT_SHOWN_TEXT, FailureReason.internal_error)
        return outcome

    def _preferences(self, session: Session) -> Preferences | None:
        """The user's saved answer style. A failure costs the style, never the answer: then None."""
        try:
            return self._store.get_preferences(session.scope.user_id)
        except Exception as error:
            logger.error("Reading the preferences failed: %s", type(error).__name__)
            return None

    async def _memory(self, session: Session, recorder: TurnRecorder) -> dict[str, Any]:
        """What the user asked to remember, for Deps. A failure costs the memory, never the answer.

        Checked again: the database may hold a text or a kind that is refused today.
        """

        def read() -> tuple[list[MemoryItem], list[MemoryItem]]:
            usable, unusable = [], []
            for item in self._store.list_memories(session.scope.user_id):
                try:
                    usable.append(item.model_copy(update={"text": check_item(item.kind, item.text)}))
                except MemoryRefused:
                    logger.warning("Item %d of the memory was left out", item.id)
                    unusable.append(item)
            return usable, unusable

        try:
            usable, unusable = await asyncio.to_thread(read)
        except Exception as error:
            logger.error("Reading the memory failed: %s", type(error).__name__)
            recorder.set(memory=["not readable"])
            return {"memory": None}
        left_out = [f"{item.kind} {item.id} left out" for item in unusable]
        recorder.set(memory=[f"{item.kind} {item.id}" for item in usable] + left_out)
        return {"memory": usable, "unusable": [item.id for item in unusable]}

    async def _tone(self, session: Session, recorder: TurnRecorder) -> Tone | None:
        """The personal tone, else the company-wide one. A failure costs the tone, never the answer: then None."""
        try:
            personal, company = self._store.get_tones(session.scope.user_id)
            if (tone := personal or company) is None:
                recorder.set(tone="built-in")
                return None
            # Checked again: the database may hold a text that today's check refuses.
            tone = tone.model_copy(update={"text": await self._check_tone(tone.text)})
            saved = f"personal, saved {tone.updated_at.astimezone(UTC):%Y-%m-%d %H:%M:%S} UTC"
            recorder.set(tone=saved if tone.version is None else f"company v{tone.version}")
            return tone
        except Exception as error:
            logger.error("Reading the tone failed: %s", type(error).__name__)
            recorder.set(tone="built-in (not readable)")
            return None

    async def _find_examples(self, turn: _Turn, question: str) -> Search:
        if not self._settings.use_golden_bucket:
            return Search()
        with _step(turn, "examples", "golden bucket") as step:
            search = await self._bucket.find(question)
            shown = search.matches or ([search.closest] if search.closest else [])
            step.detail.update(
                method=search.method,
                used=len(search.matches),
                closest=[f"{match.trio.id} v{match.trio.version} ({match.similarity:.2f})" for match in shown],
            )
            return search

    def _record_gap(self, turn: _Turn, question: str, search: Search) -> None:
        """A question about the data without a similar example shows the analysts which one to write."""
        if search.matches or not self._settings.use_golden_bucket or not turn.deps.query_worked:
            return
        closest = search.closest
        try:
            self._store.add_gap(question, search.method, closest and closest.trio.id, closest and closest.similarity)
        except sqlite3.Error as error:
            logger.error("Recording a question without an example failed: %s", type(error).__name__)

    def _blocked(self, session: Session) -> str | None:
        """The text for a blocked or paused user. If the store cannot be read, the error ends the turn."""
        now = _clock()
        block = self._blocks.current(session.scope.user_id, now)
        return block.message(now) if block else None

    async def _check(self, session: Session, turn: _Turn) -> str:
        """The rewritten question. Raises `_End("refused", ...)` for off-topic and malicious messages."""
        with _step(turn, "gate", "safety check") as step:
            result = await self._run_gate(session, turn)
            if _has_private(session._masker, [result.question]):
                # The model only saw masked text, so it made this up or put it together.
                logger.error("Private data in a rewritten question")
                raise GateUnavailable("private data in the rewritten question")
            turn.label = result.label
            turn.recorder.set(label=result.label)
            # For developers only, never shown to the user.
            private = _has_private(session._masker, [result.reason])
            step.detail["reason"] = "[removed]" if private else result.reason
            # No await from here on: a message is counted if, and only if, the check gave a result.
            hold = self._record_label(session, turn, result.label)
            if hold:
                raise _End("refused", hold, FailureReason.blocked)
            if result.label == Label.off_topic:
                raise _End("refused", OFF_TOPIC_TEXT)
            if result.label != Label.allowed:
                raise _End("refused", REFUSED_TEXT)
            return result.question

    async def _run_gate(self, session: Session, turn: _Turn) -> GateResult:
        recent = self._recent(session)
        with capture_run_messages() as messages:  # a failed check has no result, but its calls cost money too
            try:
                result = await gate.check(turn.message, recent, self._gate_model, timeout_s=_GATE_S)
            except GateUnavailable as error:
                record_responses(turn.recorder, messages, kind="safety check")
                record_attempts(turn.recorder, getattr(error.__cause__, "attempts", None))
                raise
        record_responses(turn.recorder, result.new_messages(), kind="safety check")
        return result.output

    def _record_label(self, session: Session, turn: _Turn, label: Label) -> str | None:
        """Count the message. Returns the text of the block in force, if any.

        That block may come from this message or, meanwhile, from another session of the user. In the second
        case it also stops an allowed message, so that parallel sessions cannot get around a block.

        If the store fails, the label still decides. An allowed message goes on: it has passed the check, and
        the missing entry only means that the user's off-topic messages keep counting.
        """
        try:
            self._blocks.record(session.scope.user_id, label, _clock())
            return self._blocked(session)
        except sqlite3.Error as error:
            logger.error("Recording a safety check failed: %s", type(error).__name__)
            turn.recorder.add_step("save", "safety check", error=type(error).__name__)
            return None

    # What earlier turns contribute: nothing if the user's brands have changed since

    def _recent(self, session: Session) -> list[tuple[str, str]]:
        """The last messages, for the safety check."""
        if not self._store.same_brands(session.scope, session.chat_id):
            return []
        messages = self._store.list_messages(session.scope.user_id, session.chat_id)
        return [(message.role, message.text) for message in messages[-MAX_RECENT:]]

    def _history(self, session: Session) -> list[ModelMessage]:
        """The last turns, for the agent."""
        try:
            if not self._store.same_brands(session.scope, session.chat_id):
                return []
            turns = self._store.model_history(
                session.scope.user_id, session.chat_id, self._settings.history_turns
            )
        except sqlite3.Error as error:
            logger.error("Reading the history failed: %s", type(error).__name__)
            return []
        messages = []
        for stored in turns:
            try:
                messages += ModelMessagesTypeAdapter.validate_json(stored)
            except ValueError:
                logger.warning("A damaged turn was left out of the history")
        return messages

    # Deleting reports. Only `confirm` awaits, and only to pass a reply on to `send`

    async def confirm(
        self,
        session: Session,
        request_id: int,
        answer: str,
        on_progress: Callable[[str], None] = lambda text: None,
        *,
        on_message: Callable[[str, bool], None] = _ignore,
    ) -> TurnResult:
        """The user's reply to a deletion list. No model reads it, unless it is neither a clear yes nor a clear no.

        Such a reply cancels the deletion and is then answered as a new message. A result with `pending_deletion`
        means that the list still waits, because more than 10 reports need the number instead of a yes.
        `on_message` is only for a reply that is answered as a new message.
        """
        if session._task is not None:
            return TurnResult(status="refused", message=BUSY_TEXT)
        waiting = session._waiting
        if waiting is None or waiting.request.request_id != request_id:
            turn = self._new_turn(session, on_progress)
            return self._finish(session, turn, _End("refused", NOT_WAITING_TEXT))
        decision = _decision(answer, waiting.request)
        if decision is None:
            return await self.send(session, answer, on_progress, on_message=on_message)
        turn = self._new_turn(session, on_progress)
        try:
            if decision != "no" and (reason := self._blocked(session)):
                self._cancel_waiting(session, turn.recorder)
                end = _End("refused", reason, FailureReason.blocked)
            else:
                turn.message = answer.strip() or "(no answer)"  # one of our fixed answers, so nothing private
                turn.recorder.set_message(turn.message)
                if decision == "number":
                    _trace_deletion(turn.recorder, waiting.request, "number needed", waiting.request.reports)
                    end = waiting.request
                else:
                    end = self._answer(session, turn, waiting, decision == "yes")
        except Exception as error:
            logger.error("A deletion failed: %s", type(error).__name__)
            self._cancel_waiting(session, turn.recorder)
            end = _End("failed", NOT_DELETED_TEXT, FailureReason.internal_error)
        return self._finish(session, turn, end)

    def _answer(self, session: Session, turn: _Turn, waiting: _Waiting, yes: bool) -> _End:
        """Delete the stored list, or cancel."""
        user_id, request = session.scope.user_id, waiting.request
        if not yes:
            self._store.cancel_pending(user_id, request.request_id)
        # Returns nothing if the request was cancelled elsewhere, or if all its reports are gone.
        deleted = self._store.confirm_deletion(user_id, request.request_id) if yes else []
        session._waiting = None
        _trace_deletion(turn.recorder, request, "deleted" if deleted else "cancelled", deleted or request.reports)
        if not deleted:
            turn.history = self._cancelled_history(session, waiting)
            return _End("refused", NOT_WAITING_TEXT) if yes else _End("ok", CANCELLED_TEXT)
        text = f"Deleted {_count(len(deleted))}."
        if gone := len(request.reports) - len(deleted):
            text += f" {_count(gone)} on the list no longer existed."
        result = f"The user confirmed. Deleted: report numbers {_ids(deleted)}."
        turn.history = [*close_deletion(waiting.messages, result), ModelResponse(parts=[TextPart(text)])]
        return _End("ok", text)

    def _cancelled_history(self, session: Session, waiting: _Waiting) -> list[ModelMessage]:
        result = f"Cancelled: the user did not confirm. Nothing was deleted. The list the user saw:\n{waiting.listed}"
        return [*close_deletion(waiting.messages, result), ModelResponse(parts=[TextPart(CANCELLED_TEXT)])]

    def _cancel_waiting(self, session: Session, recorder: TurnRecorder) -> bool:
        """Whether a deletion was waiting. Afterwards nothing can confirm it, even if the store fails."""
        waiting, session._waiting = session._waiting, None
        if waiting is None:
            return False
        _trace_deletion(recorder, waiting.request, "cancelled", waiting.request.reports)
        user_id = session.scope.user_id
        try:
            self._store.cancel_pending(user_id, waiting.request.request_id)
            history = _history_json(self._cancelled_history(session, waiting), session._masker)
            self._store.add_message(
                user_id, session.chat_id, recorder.turn_id, "assistant", CANCELLED_TEXT, model_history=history
            )
        except Exception as error:
            logger.error("Storing a cancelled deletion failed: %s", type(error).__name__)
        return True

    def _request_deletion(self, session: Session, turn: _Turn, outcome: Outcome) -> PendingDeletion | _End:
        """Store the exact list that the user must confirm."""
        try:
            request = self._store.create_deletion(session.scope.user_id, session.chat_id, outcome.to_delete)
            hidden = self._store.reports_of_other_brands(session.scope)
        except Exception as error:
            logger.error("Storing a deletion request failed: %s", type(error).__name__)
            return _failed(FailureReason.internal_error)
        if request is None:  # deleted in another session since the search
            turn.recorder.add_step("tool", "deletion request", result="nothing found", report_ids=[])
            history = close_deletion(outcome.messages, ALREADY_GONE_TEXT)
            turn.history = [*history, ModelResponse(parts=[TextPart(ALREADY_GONE_TEXT)])]
            return _End("ok", ALREADY_GONE_TEXT)
        session._waiting = _Waiting(request, outcome.messages, _listed(request, session._masker, hidden))
        _trace_deletion(turn.recorder, request, "waiting", request.reports)
        return request

    # The end of a turn. No function below may await

    def _finish(self, session: Session, turn: _Turn, end: Outcome | PendingDeletion | _End) -> TurnResult:
        """Save, store and trace. No failure in here may lose the answer."""
        code, reply, message, history = turn.recorder.code, None, None, turn.history
        pending = traced = offer = None
        can_rate = False
        if isinstance(end, Outcome) and end.to_delete:
            end = self._request_deletion(session, turn, end)
            history = turn.history
        if isinstance(end, PendingDeletion):
            pending, status, failure = end, "awaiting_confirmation", None
            how = f"Type {len(end.reports)} to confirm" if end.needs_number else "Answer yes to confirm"
            shown = f"{_count(len(end.reports))} will be deleted permanently. {how}.\n\n{session._waiting.listed}"
            traced = f"Asked to confirm the deletion of reports {_ids(end.reports)}."  # no titles in the trace
        elif isinstance(end, Outcome):
            reply, failure = self._save_report(session, turn, end)
            status, shown = "partial" if reply.missing else "ok", _as_text(reply)
            history = end.messages
            can_rate = reply.kind != "question"
            asked = reply.kind in ("answer", "report")
            if status == "ok" and asked and not turn.deps.remembered and turn.deps.memory is not None:
                offer = self._offer(session, turn)
        else:
            status, failure = end.status, end.failure
            shown = message = f"{end.text} (Code: {code})" if status == "failed" else end.text
            if status == "refused" and turn.label in (Label.off_topic, Label.malicious):
                history = [ModelRequest.user_text_prompt(REFUSED_MESSAGE), ModelResponse(parts=[TextPart(shown)])]
                can_rate = failure is None  # not the text of a block that starts with this message
        text = shown
        lines = []
        if turn.deps and turn.deps.memory is None:  # a missing definition can change the figures
            lines.append(MEMORY_DOWN_TEXT)
        if turn.deps and turn.deps.remembered:
            # By code and after every kind of end: the user always sees exactly what was saved. An offer waits.
            lines += [f'I will remember: "{saved}"' for saved in turn.deps.remembered]
        if lines:
            offer = "\n".join(lines)
            text = f"{shown}\n\n{offer}"
        elif offer:  # shown even if the messages cannot be stored: it is never made again
            text, history = f"{shown}\n\n{offer}", _with_offer(history, offer)
        rateable = turn.message is not None and self._store_messages(session, turn, text, status, history, can_rate)
        self._write_trace(turn.recorder, status, failure, traced or shown)
        return TurnResult(
            status=status,
            reply=reply,
            pending_deletion=pending,
            message=message,
            code=code,
            saved_report_id=turn.saved[-1].report_id if turn.saved else None,
            answer_id=turn.recorder.turn_id if rateable else None,
            offer=offer,
        )

    def _offer(self, session: Session, turn: _Turn) -> str | None:
        """After enough requests for the same style: ask, once ever for each kind, whether to always use it.

        At most one for each answer. A second kind keeps its offer for its next request.
        """
        for kind, value in turn.deps.style_requests.items():
            try:
                with _step(turn, "save", "offer") as step:
                    made = self._store.add_offer(
                        session.scope.user_id, kind, value, self._settings.requests_before_offer
                    )
                    step.detail.update(value=value, made=made)
            except Exception as error:
                logger.error("Recording an offer failed: %s", type(error).__name__)
                continue
            if made:
                return OFFER_TEXTS[value]
        return None

    def _write_trace(
        self, recorder: TurnRecorder, status: TurnStatus, failure: FailureReason | None, shown: str
    ) -> None:
        try:
            record = recorder.finish(status, failure, shown)
            write_record(self._settings.trace_path, record)
            if self._sender:
                self._sender.send(record)
        except Exception as error:
            logger.error("Writing the trace failed: %s", type(error).__name__)

    def _save_report(self, session: Session, turn: _Turn, outcome: Outcome) -> tuple[Reply, FailureReason | None]:
        """Save a complete report. If that fails, the reply says so in `missing`."""
        reply = outcome.reply
        if reply.kind != "report" or reply.missing:
            return reply, outcome.failure
        title = _shorten(reply.title, _REPORT_TITLE_CHARS)
        if any(info.title == title for info in turn.saved):  # the model has already saved it with its tool
            return reply, outcome.failure

        user_id = session.scope.user_id

        def save(version_of: int | None):
            # A new version of an incomplete report stays incomplete, unless this turn got data for it.
            base = self._store.get_report(user_id, version_of) if version_of is not None else None
            incomplete = base is not None and base.incomplete and not turn.deps.query_worked
            return self._store.save_report(user_id, session.chat_id, title, reply.text, version_of, incomplete)

        try:
            with _step(turn, "save", "report"):
                try:
                    info = save(reply.version_of)
                except LookupError:  # the model gave a wrong number
                    info = save(None)
        except Exception as error:
            logger.error("Saving a report failed: %s", type(error).__name__)
            return reply.model_copy(update={"missing": NOT_SAVED_TEXT}), FailureReason.internal_error
        turn.saved.append(info)
        # A later "make it shorter" needs the number for version_of, and the model only trusts tool results.
        for part in outcome.messages[-1].parts:
            if isinstance(part, ToolReturnPart) and part.tool_name == REPLY_TOOL:
                part.content = f"Shown to the user and saved as report number {info.report_id}."
        return reply, outcome.failure

    def _store_messages(
        self,
        session: Session,
        turn: _Turn,
        shown: str,
        status: TurnStatus,
        history: list[ModelMessage] | None,
        can_rate: bool,
    ) -> bool:
        """Whether the answer is stored and can be rated."""
        rateable = False
        user_id, chat_id, turn_id = session.scope.user_id, session.chat_id, turn.recorder.turn_id
        try:
            with _step(turn, "save", "messages"):
                model_history = _history_json(history, session._masker) if history else None
                is_first = not self._store.list_messages(user_id, chat_id)
                self._store.add_message(user_id, chat_id, turn_id, "user", turn.message, status)
                self._store.add_message(
                    user_id, chat_id, turn_id, "assistant", shown, status, model_history, can_rate
                )
                rateable = can_rate
                if is_first:
                    self._store.set_chat_title(user_id, chat_id, _shorten(turn.message, _TITLE_CHARS))
        except Exception as error:
            logger.error("Storing the messages failed: %s", type(error).__name__)
        return rateable
