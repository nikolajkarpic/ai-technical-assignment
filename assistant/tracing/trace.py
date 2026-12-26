"""Local turn trace (D5, R7): one masked JSON line per chat turn.

Tracing never affects the chat: apart from the caller's own exception inside `step()`,
problems are logged or written as placeholders, not raised.
"""

import logging
import math
import os
import re
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from datetime import time as clock_time
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, get_args

from pydantic import BaseModel, TypeAdapter

from assistant.models import FailureReason, Step, TurnRecord, TurnStatus

log = logging.getLogger(__name__)

# No 0/O or 1/I/L, so that a code can be read aloud.
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
MAX_CHARS = 4000
CUT_MARK = "...[cut]"
REMOVED = "[removed]"
UNAVAILABLE = "[unavailable]"
_MAX_DEPTH = 20
_SETTABLE = ("question", "label", "model", "cost_usd", "tone", "memory")
_API_KEY = re.compile(r"sk-(?:ant|lf)-[\w-]{8,}|AIza[\w-]{20,}|\bAQ\.[\w-]{20,}")
_WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
# Plural "tokens" is left out on purpose: input_tokens and output_tokens are counts.
_SECRET_WORDS = {"key", "keys", "secrets", "passwords", "credential", "credentials"}
_SECRET_ENDINGS = ("apikey", "secretkey", "token", "password", "passwd", "secret", "authorization")
_write_lock = threading.Lock()


def _is_secret_key(key: str) -> bool:
    return any(
        word in _SECRET_WORDS or word.endswith(_SECRET_ENDINGS)
        for word in (w.lower() for w in _WORDS.findall(key))
    )


def _count(value: Any) -> int:
    """A non-negative integer, or 0 for anything odd."""
    try:
        if isinstance(value, (int, float, Decimal)) and 0 <= value < 2**63:
            return int(value)
    except Exception:
        pass
    return 0


class TurnRecorder:
    """Collects one turn.

    Query result rows must not be put into step details, only their number. The recorder
    cannot tell rows from other lists, so that is the caller's job.
    """

    def __init__(self, *, chat_id: int, user_id: str, message: str, mask: Callable[[str], str]):
        self.turn_id = uuid.uuid4().hex
        self.code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        self._chat_id = chat_id
        self._user_id = user_id
        self._message = message
        self._mask = mask
        self._started_at = datetime.now(UTC)
        self._start = time.monotonic()
        self._steps: list[Step] = []
        self._fields: dict[str, Any] = {}
        self._usage = {"input_tokens": 0, "output_tokens": 0, "bytes_scanned": 0, "cached_tokens": 0}
        self._record: TurnRecord | None = None

    def set_message(self, text: str) -> None:
        """Replace the message, once the masked text is known."""
        self._message = text

    @property
    def cost_usd(self) -> float | None:
        """The cost of all steps so far. None if the price of one of them is unknown."""
        costs = [step.detail["cost_usd"] for step in self._steps if "cost_usd" in step.detail]
        return None if None in costs else sum(costs)

    @contextmanager
    def step(self, kind: str, name: str, **detail: Any) -> Iterator[Step]:
        step = Step.model_construct(
            kind=kind, name=name, detail=detail, start_ms=self._elapsed_ms(), duration_ms=0, error=None
        )
        self._steps.append(step)
        start = time.monotonic()
        try:
            yield step
        except BaseException as exc:  # CancelledError is not an Exception
            step.error = self._error_text(exc)
            raise
        finally:
            step.duration_ms = int((time.monotonic() - start) * 1000)

    def add_step(
        self, kind: str, name: str, duration_ms: int = 0, error: str | None = None, **detail: Any
    ) -> None:
        """Add a step that has just ended."""
        start_ms = max(0, self._elapsed_ms() - _count(duration_ms))
        self._steps.append(
            Step.model_construct(
                kind=kind, name=name, detail=detail, start_ms=start_ms, duration_ms=duration_ms, error=error
            )
        )

    def _elapsed_ms(self) -> int:
        return int((time.monotonic() - self._start) * 1000)

    def set(self, **fields: Any) -> None:
        """Set question, label, model, cost_usd, tone or memory.

        An unknown name or a value of the wrong type is logged and dropped, never raised.
        """
        for name, value in fields.items():
            if name not in _SETTABLE:
                log.warning("Unknown trace field ignored: %s", name)
                continue
            try:
                adapter = TypeAdapter(TurnRecord.model_fields[name].annotation)
                self._fields[name] = adapter.validate_python(value)
            except Exception:
                log.warning("Bad value ignored for trace field %s", name)

    def add_usage(
        self, input_tokens: int = 0, output_tokens: int = 0, bytes_scanned: int = 0, cached_tokens: int = 0
    ) -> None:
        for name, value in zip(self._usage, (input_tokens, output_tokens, bytes_scanned, cached_tokens)):
            self._usage[name] += _count(value)

    def finish(
        self, status: TurnStatus, failure: FailureReason | None = None, reply: str | None = None
    ) -> TurnRecord:
        """Mask everything and build the record. Later calls return the first record."""
        if self._record is not None:
            return self._record
        if status not in get_args(TurnStatus):
            log.warning("Unknown turn status in trace")
            status, failure = "failed", failure or FailureReason.internal_error
        if failure is not None:
            try:
                failure = FailureReason(failure)
            except Exception:
                failure = FailureReason.internal_error
        if status == "failed" and failure is None:
            failure = FailureReason.internal_error
        fields = dict(self._fields)
        if fields.get("question") is not None:
            fields["question"] = self._text(fields["question"])
        self._record = TurnRecord(
            turn_id=self.turn_id,
            code=self.code,
            chat_id=self._chat_id,
            user_id=self._user_id,
            started_at=self._started_at,
            message=self._text(self._message),
            steps=[self._clean_step(step) for step in list(self._steps)],
            duration_ms=int((time.monotonic() - self._start) * 1000),
            status=status,
            failure=failure,
            reply=None if reply is None else self._text(reply),
            **fields,
            **self._usage,
        )
        return self._record

    def _clean_step(self, step: Step) -> Step:
        detail = self._clean(step.detail)
        return Step(
            kind=self._text(step.kind),
            name=self._text(step.name),
            detail=detail if isinstance(detail, dict) else {"value": detail},
            start_ms=_count(step.start_ms),
            duration_ms=_count(step.duration_ms),
            error=None if step.error is None else self._text(step.error),
        )

    def _masked(self, value: str) -> str:
        """Mask and remove API keys, without cutting."""
        try:
            text = self._mask(str.__str__(value))
            text = text.encode("utf-8", "replace").decode("utf-8")  # lone surrogates
            return _API_KEY.sub(REMOVED, text)
        except Exception:
            return UNAVAILABLE

    def _text(self, value: Any) -> str:
        if not isinstance(value, str):
            value = type(value).__name__
        text = self._masked(value)
        return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + CUT_MARK

    def _error_text(self, exc: BaseException) -> str:
        name = type(exc).__name__
        try:
            message = str(exc)
        except Exception:
            message = UNAVAILABLE
        return self._text(f"{name}: {self._masked(message)}") if message else name

    def _clean(self, value: Any, depth: int = 0) -> Any:
        """A masked, JSON serialisable copy. Unknown objects become their type name, never repr."""
        try:
            if depth > _MAX_DEPTH:
                return type(value).__name__
            if isinstance(value, Enum):
                return self._clean(value.value, depth + 1)
            if isinstance(value, str):
                return self._text(value)
            if value is None or isinstance(value, bool):
                return value
            if isinstance(value, int) and value.bit_length() <= 64:
                return int(value)
            if isinstance(value, float):
                return float(value) if math.isfinite(value) else str(float(value))
            if isinstance(value, (date, clock_time)):
                return self._text(value.isoformat())
            if isinstance(value, Decimal):
                return self._text(str(value))
            if isinstance(value, BaseModel):
                return self._clean(value.model_dump(), depth + 1)
            if isinstance(value, dict):
                out: dict[str, Any] = {}
                for key, item in list(value.items()):
                    name = self._clean(key, depth + 1)
                    name = unique = name if isinstance(name, str) else str(name)
                    number = 2
                    while unique in out:  # two keys can mask to the same text
                        unique, number = f"{name} ({number})", number + 1
                    secret = isinstance(key, str) and _is_secret_key(key)
                    out[unique] = REMOVED if secret else self._clean(item, depth + 1)
                return out
            if isinstance(value, (list, tuple)):
                return [self._clean(item, depth + 1) for item in value]
        except Exception:
            pass
        return type(value).__name__


def write_record(path: Path, record: TurnRecord) -> bool:
    """Append one JSON line. Returns False, and never raises, if it cannot."""
    # ponytail: one lock per process; two processes on one file would need a file lock.
    try:
        line = record.model_dump_json().encode("utf-8") + b"\n"
        path = Path(path)
        with _write_lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a+b") as file:
                if file.tell():  # do not glue the record to a half-written line
                    file.seek(-1, os.SEEK_END)
                    if file.read(1) != b"\n":
                        line = b"\n" + line
                file.write(line)
        return True
    except Exception as exc:
        log.warning("Could not write the trace to %s: %s", path, type(exc).__name__)
        return False


def read_records(path: Path) -> list[TurnRecord]:
    """All readable records in file order. Damaged lines are skipped."""
    # ponytail: reads the whole file; rotate it if it grows large.
    try:
        data = Path(path).read_bytes()
    except FileNotFoundError:
        return []
    except OSError as exc:
        log.warning("Could not read the trace file %s: %s", path, type(exc).__name__)
        return []
    records = []
    # Split on "\n" only: JSON strings may hold other line separators, such as U+2028.
    for line in data.split(b"\n"):
        try:
            records.append(TurnRecord.model_validate_json(line))
        except ValueError:
            continue
    return records


def find_record(path: Path, code: str) -> TurnRecord | None:
    """The record written last with this code, ignoring case."""
    wanted = code.strip().upper()
    return next((r for r in reversed(read_records(path)) if r.code.upper() == wanted), None)
