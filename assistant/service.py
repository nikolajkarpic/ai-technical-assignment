"""The only way into the assistant, for the CLI now and the API later. All safety rules are applied in here.

Every message takes the same steps: block check, length check, masking, safety check, agent, output check,
storage, trace. A step that cannot run ends the turn.
"""

import asyncio
import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime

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
    record_attempts,
    record_responses,
    run_analyst,
)
from assistant.config import Settings, export_google_env, list_executives, load_scope
from assistant.data.warehouse import DatabaseDown, Warehouse
from assistant.llm.models import NoModelAvailable, build_model, check_keys, classify_error
from assistant.models import FailureReason, GateResult, Label, Reply, Scope, Step, TurnResult, TurnStatus
from assistant.safety import gate
from assistant.safety.blocks import Blocks
from assistant.safety.gate import MAX_RECENT, GateUnavailable
from assistant.safety.masking import Masker, mask_patterns
from assistant.storage.store import Store
from assistant.tracing.trace import TurnRecorder, write_record

logger = logging.getLogger(__name__)

NOT_PROCESSED = "[not processed]"  # recorded instead of a message that was never masked
_GRACE_S = 5  # the agent keeps to the turn limit itself; this one is for anything that hangs
# Per model: long enough for a long report, and a hanging first model leaves the second one its full time
# within the query phase.
_MAIN_REQUEST_S = 45
# Per model and for the whole check: a hanging first model leaves time for the next one.
_GATE_REQUEST_S = 12
_GATE_S = 30
# One for the process: the word lists are shared, and a stopped turn may still be masking in its thread when
# the next message of the same session comes.
_mask_lock = threading.Lock()
_TITLE_CHARS = 60
_REPORT_TITLE_CHARS = 120

BUSY_TEXT = "I am still working on your last question. Wait for the answer, or stop it first."
EMPTY_TEXT = "Please type a question, for example: How much did we sell last month?"
STOPPED_TEXT = "Stopped. You can ask your next question."
UNCHECKED_TEXT = "Your message could not be checked for safety, so it went no further. Please try again in a minute."
REPHRASE_TEXT = "Your message could not be checked for safety, so it went no further. Please ask it in other words."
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

    @property
    def scope(self) -> Scope:
        return self._scope

    @property
    def chat_id(self) -> int:
        return self._chat_id

    def __repr__(self) -> str:
        return f"Session(user_id={self._scope.user_id!r}, chat_id={self._chat_id})"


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
    started: float = field(default_factory=time.monotonic)
    message: str | None = None  # masked. None: masking has not succeeded, so nothing of it may be kept
    label: Label | None = None
    deps: Deps | None = None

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


def _careful(on_progress: Callable[[str], None]) -> Callable[[str], None]:
    def show(text: str) -> None:
        try:
            on_progress(text)
        except Exception as error:
            logger.warning("Showing progress failed: %s", type(error).__name__)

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


def _has_private(masker: Masker, texts: list[str | None]) -> bool:
    return any(masker.find_private(text) for text in texts if text)


def _history_json(messages: list[ModelMessage], masker: Masker) -> str | None:
    """The turn as later turns see it. None if the model put private data into a tool call."""
    calls = [part for message in messages for part in message.parts if isinstance(part, ToolCallPart)]
    if _has_private(masker, [str(value) for call in calls for value in call.args_as_dict().values()]):
        logger.warning("A turn was left out of the history: private data in a tool call")
        return None
    return ModelMessagesTypeAdapter.dump_json(messages).decode()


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
        self._store = Store(settings.database_path)
        self._blocks = Blocks(self._store, settings)
        self._runner = runner
        self._warehouse: Warehouse | None = None  # see _connect
        self._model_problems: list[str] = []
        self._main_model = main_model or self._build_model(settings.main_models, _MAIN_REQUEST_S)
        self._gate_model = gate_model or self._build_model(settings.gate_models, _GATE_REQUEST_S)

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
        problems, warnings = list(self._model_problems), []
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
                    problems.append(f"{text} {_LOGIN_HELP}")
                elif "GOOGLE_CLOUD_PROJECT" in text:  # names what to correct
                    problems.append(text)
                else:
                    warnings.append(f"{text} {_NO_DATA_TEXT}")
            except Exception as error:
                logger.error("Connecting to BigQuery failed: %s", type(error).__name__)
                problems.append(f"Google Cloud could not be used with the current login. {_LOGIN_HELP}")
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
        scope = load_scope(user_id, self._settings)
        if not scope.has_access:
            raise LookupError("unknown user, or a user without access")
        return Session(scope, self._store.create_chat(scope).chat_id)

    # One turn

    async def send(
        self, session: Session, text: str, on_progress: Callable[[str], None] = lambda text: None
    ) -> TurnResult:
        """Answer one message. Failures come back as a result; only a cancellation from outside is raised."""
        if session._task is not None:
            return TurnResult(status="refused", message=BUSY_TEXT)
        recorder = TurnRecorder(
            chat_id=session.chat_id, user_id=session.scope.user_id, message=NOT_PROCESSED, mask=mask_patterns
        )
        turn = _Turn(recorder, _careful(on_progress))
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

    def stop(self, session: Session) -> bool:
        """End the running turn. True: `send` returns "stopped". False: nothing runs, or the answer is ready."""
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

    async def _ask(self, session: Session, turn: _Turn) -> Outcome:
        if self._main_model is None or self._gate_model is None:
            raise _End("failed", SETUP_TEXT, FailureReason.internal_error)
        turn.on_progress("Checking your question")
        question = await self._check(session, turn)
        turn.recorder.set(question=question)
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
        )
        outcome = await run_analyst(question, self._history(session), turn.deps, self._main_model)
        reply = outcome.reply
        if outcome.failure == FailureReason.internal_error:
            raise _End("failed", reply.text, outcome.failure)
        # run_analyst has checked this already. This is the last safety net before anything is shown or kept.
        if _has_private(session._masker, [reply.text, reply.title, reply.missing, *reply.choices]):
            logger.error("Private data in a finished reply")
            raise _End("failed", NOT_SHOWN_TEXT, FailureReason.internal_error)
        return outcome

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

    # The end of a turn. No function below may await

    def _finish(self, session: Session, turn: _Turn, end: Outcome | _End) -> TurnResult:
        """Save, store and trace. No failure in here may lose the answer."""
        code, reply, message, history = turn.recorder.code, None, None, None
        if isinstance(end, Outcome):
            reply, failure = self._save_report(session, turn, end)
            status, shown = "partial" if reply.missing else "ok", _as_text(reply)
            history = end.messages
        else:
            status, failure = end.status, end.failure
            shown = message = f"{end.text} (Code: {code})" if status == "failed" else end.text
            if status == "refused" and turn.label in (Label.off_topic, Label.malicious):
                history = [ModelRequest.user_text_prompt(REFUSED_MESSAGE), ModelResponse(parts=[TextPart(shown)])]
        if turn.message is not None:
            self._store_messages(session, turn, shown, status, history)
        try:
            write_record(self._settings.trace_path, turn.recorder.finish(status, failure, shown))
        except Exception as error:
            logger.error("Writing the trace failed: %s", type(error).__name__)
        return TurnResult(
            status=status,
            reply=reply,
            message=message,
            code=code,
            saved_report_id=turn.saved[-1].report_id if turn.saved else None,
        )

    def _save_report(self, session: Session, turn: _Turn, outcome: Outcome) -> tuple[Reply, FailureReason | None]:
        """Save a complete report. If that fails, the reply says so in `missing`."""
        reply = outcome.reply
        if reply.kind != "report" or reply.missing:
            return reply, outcome.failure
        title = _shorten(reply.title, _REPORT_TITLE_CHARS)
        if any(info.title == title for info in turn.saved):  # the model has already saved it with its tool
            return reply, outcome.failure

        def save(version_of: int | None):
            return self._store.save_report(session.scope.user_id, session.chat_id, title, reply.text, version_of)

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
        self, session: Session, turn: _Turn, shown: str, status: TurnStatus, history: list[ModelMessage] | None
    ) -> None:
        user_id, chat_id, turn_id = session.scope.user_id, session.chat_id, turn.recorder.turn_id
        try:
            with _step(turn, "save", "messages"):
                model_history = _history_json(history, session._masker) if history else None
                is_first = not self._store.list_messages(user_id, chat_id)
                self._store.add_message(user_id, chat_id, turn_id, "user", turn.message, status)
                self._store.add_message(user_id, chat_id, turn_id, "assistant", shown, status, model_history)
                if is_first:
                    self._store.set_chat_title(user_id, chat_id, _shorten(turn.message, _TITLE_CHARS))
        except Exception as error:
            logger.error("Storing the messages failed: %s", type(error).__name__)
