"""Sends finished turns to Langfuse, if it is set up. The chat never waits for it, and never fails because of it.

It only gets the masked record that is also written to the local file. OpenTelemetry's own background sender is not
used, because it has no public way to limit how long closing takes.
"""

import base64
import json
import logging
import threading
from collections.abc import Mapping
from queue import Full, Queue
from typing import Any

from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.trace.id_generator import RandomIdGenerator
from opentelemetry.trace import set_span_in_context

from assistant.config import Settings
from assistant.models import Step, TurnRecord

logger = logging.getLogger(__name__)
# Its messages can hold parts of a server's reply. We log our own.
logging.getLogger("opentelemetry").setLevel(logging.CRITICAL)

REQUEST_S = 5
CLOSE_S = 3  # FR-007
_MAX_WAITING = 200  # turns
_MODEL_KINDS = ("model", "safety check")
_TYPES = {"query": "tool", "tool": "tool", "examples": "retriever", "check": "guardrail"}


class _Ids(RandomIdGenerator):
    """Uses our turn ID as the trace ID, so that a record and its trace can be found by the same number."""

    trace_id = 0
    main_span: int | None = None  # of the next trace

    def generate_trace_id(self) -> int:
        return self.trace_id

    def generate_span_id(self) -> int:
        span_id, self.main_span = self.main_span, None
        return span_id or super().generate_span_id()


def main_span_id(turn_id: str) -> str:
    """Fixed, so that the evaluation can attach scores to it."""
    return turn_id[:16]


class _Spans:
    """Turns a record into spans. Used by one thread at a time."""

    def __init__(self):
        self._ids, self._memory = _Ids(), InMemorySpanExporter()
        provider = TracerProvider(
            resource=Resource({"service.name": "retail-assistant"}),  # `create` would add details of this computer
            id_generator=self._ids,
            shutdown_on_exit=False,
        )
        provider.add_span_processor(SimpleSpanProcessor(self._memory))
        self._tracer = provider.get_tracer("assistant")

    def build(self, record: TurnRecord, extra: Mapping[str, Any]) -> list[ReadableSpan]:
        self._ids.trace_id = int(record.turn_id, 16)
        self._ids.main_span = int(main_span_id(record.turn_id), 16)
        self._memory.clear()
        start = _ns(record.started_at.timestamp())
        end = start + record.duration_ms * 1_000_000
        shared = _shared(record) | extra  # Langfuse can only filter by what every span has
        root = self._tracer.start_span("turn", Context(), attributes=shared | _root(record), start_time=start)
        for number, step in enumerate(record.steps):
            # Steps can start in the same millisecond. The microseconds keep them in order.
            begin = start + step.start_ms * 1_000_000 + number * 1000
            name = f"{step.kind}: {step.name}"
            child = self._tracer.start_span(
                name, set_span_in_context(root, Context()), attributes=shared | _step(step), start_time=begin
            )
            child.end(begin + step.duration_ms * 1_000_000)
        root.end(end)
        return list(self._memory.get_finished_spans())


def _ns(seconds: float) -> int:
    return int(seconds * 1000) * 1_000_000


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _shared(record: TurnRecord) -> dict[str, Any]:
    return {
        "langfuse.trace.name": "turn",
        "langfuse.session.id": f"{record.user_id}-chat-{record.chat_id}",
        "langfuse.user.id": record.user_id,
        "langfuse.trace.tags": [record.code, record.status, *([record.failure.value] if record.failure else [])],
        "langfuse.trace.metadata.code": record.code,
    }


def _root(record: TurnRecord) -> dict[str, Any]:
    used_model = any("cost_usd" in step.detail for step in record.steps)
    details = {
        "status": record.status,
        "failure": record.failure.value if record.failure else None,
        "label": record.label.value if record.label else None,
        "question": record.question,
        "model": record.model,
        "tone": record.tone or None,
        "memory": ", ".join(record.memory) or None,
        "input_tokens": record.input_tokens,
        "cached_tokens": record.cached_tokens,
        "output_tokens": record.output_tokens,
        # Langfuse adds up the costs of the model calls. Here, a missing price is visible.
        "cost_usd": "unknown" if record.cost_usd is None and used_model else record.cost_usd,
        "bytes_scanned": record.bytes_scanned,
        "seconds": record.duration_ms / 1000,
    }
    return {
        "langfuse.observation.type": "agent",
        "langfuse.observation.input": record.message,
        "langfuse.observation.output": record.reply or "",
        "langfuse.observation.level": {"failed": "ERROR", "partial": "WARNING"}.get(record.status, "DEFAULT"),
    } | {f"langfuse.observation.metadata.{name}": value for name, value in details.items() if value is not None}


def _step(step: Step) -> dict[str, Any]:
    detail = dict(step.detail)
    attributes: dict[str, Any] = {"langfuse.observation.type": _TYPES.get(step.kind, "span")}
    if step.kind in _MODEL_KINDS:
        attributes["langfuse.observation.type"] = "generation"
        attributes["langfuse.observation.model.name"] = step.name
        read, written = detail.pop("cached_tokens", 0), detail.pop("cache_write_tokens", 0)
        usage = {  # Langfuse adds these up, so the cached tokens must not be in "input" too
            "input": detail.pop("input_tokens", 0) - read - written,
            "cache_read_input_tokens": read,
            "cache_creation_input_tokens": written,
            "output": detail.pop("output_tokens", 0),
        }
        attributes["langfuse.observation.usage_details"] = _json(usage)
        if (cost := detail.get("cost_usd")) is not None:
            attributes["langfuse.observation.cost_details"] = _json({"total": cost})
        elif "cost_usd" in detail:
            detail["cost_usd"] = "unknown"
    if "sql" in detail:
        attributes["langfuse.observation.input"] = detail.pop("sql")
    if step.error is not None:
        attributes["langfuse.observation.level"] = "ERROR"
        attributes["langfuse.observation.status_message"] = step.error
    for name, value in detail.items():
        if value is not None:
            plain = isinstance(value, (str, bool, int, float))
            attributes[f"langfuse.observation.metadata.{name}"] = value if plain else _json(value)
    return attributes


class Sender:
    """One background thread and a queue of limited size. No method raises or waits, except `close`."""

    def __init__(self, exporter: SpanExporter):
        self._exporter, self._spans = exporter, _Spans()
        self._queue: Queue = Queue(_MAX_WAITING)
        self._closing = threading.Event()
        self._failing = False
        self.lost = 0  # traces that did not arrive
        self._thread = threading.Thread(target=self._work, name="langfuse", daemon=True)
        self._thread.start()

    def send(self, record: TurnRecord, extra: Mapping[str, Any] | None = None) -> None:
        if self._closing.is_set():
            return
        try:
            self._queue.put_nowait((record, dict(extra or {})))
        except Full:
            self.lost += 1
            logger.warning("A trace was not sent to Langfuse, because too many are waiting. The local file has it.")

    def close(self, timeout_s: float = CLOSE_S) -> bool:
        """Send what is waiting, but not for longer than this. True if everything was tried."""
        self._closing.set()
        try:
            self._queue.put_nowait(None)  # wakes the thread
        except Full:
            pass
        self._thread.join(timeout_s)
        return not self._thread.is_alive()

    def _work(self) -> None:
        while not (self._closing.is_set() and self._queue.empty()):
            item = self._queue.get()
            if item is None:
                continue
            try:
                sent = self._exporter.export(self._spans.build(*item)) is SpanExportResult.SUCCESS
                problem = "it did not accept the trace"
            except Exception as error:
                sent, problem = False, type(error).__name__
            if not sent and not self._failing:  # once per outage
                logger.warning("Langfuse cannot be reached, or its keys are wrong (%s). Local traces go on.", problem)
            self._failing = not sent
            self.lost += not sent


def build_sender(settings: Settings) -> Sender | None:
    """None if Langfuse is not set up."""
    url, public, secret = settings.langfuse_base_url, settings.langfuse_public_key, settings.langfuse_secret_key
    if not (url and public and secret):
        return None
    try:
        keys = base64.b64encode(f"{public}:{secret.get_secret_value()}".encode()).decode()
        exporter = OTLPSpanExporter(
            endpoint=f"{url.rstrip('/')}/api/public/otel/v1/traces",
            headers={"Authorization": f"Basic {keys}", "x-langfuse-ingestion-version": "4"},
            timeout=REQUEST_S,
        )
        return Sender(exporter)
    except Exception as error:
        logger.warning("Langfuse is not used: %s", type(error).__name__)
        return None
