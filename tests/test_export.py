"""Sending turns to Langfuse. The requests are caught just before the network."""

import json
import logging
import threading
import time
from datetime import UTC, datetime

import pandas as pd
import pytest
import requests
from google.api_core import exceptions as api
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.sdk.trace.export import SpanExportResult
from pydantic import SecretStr

from assistant.models import FailureReason, Step, TurnRecord
from assistant.tracing import export
from assistant.tracing.export import Sender, build_sender, main_span_id
from assistant.tracing.trace import read_records
from tests.test_service import HELLO, QUERY, keys, make, no_waits  # noqa: F401  (fixtures)

LANGFUSE = {
    "langfuse_base_url": "http://localhost:3100/",
    "langfuse_public_key": "pk-lf-test",
    "langfuse_secret_key": SecretStr("sk-lf-hidden-value"),
}
MESSAGE = "Revenue in May?"


@pytest.fixture
def langfuse(settings):
    return settings.model_copy(update=LANGFUSE)


@pytest.fixture
def posted(monkeypatch):
    """The requests that would go to Langfuse, which answers with `posted.status`."""

    class Posted(list):
        status = 200

    caught = Posted()

    def send(session, request, **kwargs):
        caught.append(request)
        response = requests.Response()
        response.status_code, response._content, response.request = caught.status, b"private reply", request
        return response

    monkeypatch.setattr(requests.Session, "send", send)
    return caught


def turn(**changes):
    steps = [
        Step(kind="mask", name="message"),
        Step(kind="gate", name="safety check", duration_ms=300),
        Step(kind="model", name="claude", start_ms=400, duration_ms=1000,
             detail={"input_tokens": 50, "cached_tokens": 30, "cache_write_tokens": 15, "output_tokens": 7,
                     "cost_usd": 0.25}),
        Step(kind="query", name="Checking revenue", start_ms=1500, duration_ms=200, error="FixableQuery: no",
             detail={"sql": "SELECT 1", "rows": 3}),
    ]
    values = {
        "turn_id": "0af7651916cd43dd8448eb211c80319c", "code": "K7M2QX", "chat_id": 4, "user_id": "ceo",
        "started_at": datetime(2026, 5, 1, 12, 0, 0, 250_000, UTC), "message": MESSAGE, "steps": steps,
        "model": "claude", "input_tokens": 50, "output_tokens": 7, "cost_usd": 0.25, "bytes_scanned": 900,
        "duration_ms": 2000, "status": "ok", "reply": "Revenue was $5.",
    }  # fmt: skip
    return TurnRecord(**values | changes)


def spans_of(request):
    """Name to span, in the order of their start, with the attributes as a dict and without their prefix."""
    [resource] = ExportTraceServiceRequest.FromString(request.body).resource_spans
    found = {}
    # A step can start together with the turn, which then comes first.
    order = lambda span: (span.start_time_unix_nano, bool(span.parent_span_id))  # noqa: E731
    for span in sorted(resource.scope_spans[0].spans, key=order):
        values = {}
        for item in span.attributes:
            kind = item.value.WhichOneof("value")
            value = getattr(item.value, kind)
            values[item.key.removeprefix("langfuse.")] = (
                [entry.string_value for entry in value.values] if kind == "array_value" else value
            )
        found[span.name] = (span, values)
    return found


def sent(langfuse, posted, record, extra=None):
    sender = build_sender(langfuse)
    sender.send(record, extra)
    assert sender.close()
    [request] = posted
    return spans_of(request)


class Exporter:
    """Hangs until `release`, or gives these outcomes one after the other."""

    def __init__(self, *outcomes, hang=False):
        self.outcomes, self.calls, self.started, self.release = list(outcomes), 0, threading.Event(), threading.Event()
        if not hang:
            self.release.set()

    def export(self, spans):
        self.calls += 1
        self.started.set()
        self.release.wait(20)
        outcome = self.outcomes.pop(0) if self.outcomes else SpanExportResult.SUCCESS
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


# What is sent


def test_the_spans_match_the_record(langfuse, posted):
    record = turn()
    spans = sent(langfuse, posted, record, {"langfuse.release": "abc"})
    assert list(spans) == [
        "turn", "mask: message", "gate: safety check", "model: claude", "query: Checking revenue"
    ]  # fmt: skip
    root, start = spans["turn"][0], int(record.started_at.timestamp() * 1000)
    assert root.span_id.hex() == main_span_id(record.turn_id) and not root.parent_span_id
    for (span, values), step in zip(list(spans.values())[1:], record.steps):
        assert span.parent_span_id == root.span_id
        assert span.start_time_unix_nano // 1_000_000 == start + step.start_ms
        assert (span.end_time_unix_nano - span.start_time_unix_nano) // 1_000_000 == step.duration_ms
    assert (root.end_time_unix_nano - root.start_time_unix_nano) // 1_000_000 == 2000
    for span, values in spans.values():  # Langfuse can only filter by what every span has
        assert span.trace_id.hex() == record.turn_id
        assert (values["session.id"], values["user.id"]) == ("ceo-chat-4", "ceo")
        assert values["trace.tags"] == ["K7M2QX", "ok"] and values["release"] == "abc"

    values = spans["turn"][1]
    assert (values["observation.input"], values["observation.output"]) == (MESSAGE, "Revenue was $5.")
    details = {name: values[f"observation.metadata.{name}"] for name in ("cost_usd", "bytes_scanned", "seconds")}
    assert details == {"cost_usd": 0.25, "bytes_scanned": 900, "seconds": 2.0}
    values = spans["model: claude"][1]
    assert (values["observation.type"], values["observation.model.name"]) == ("generation", "claude")
    assert json.loads(values["observation.usage_details"]) == {
        "input": 5, "cache_read_input_tokens": 30, "cache_creation_input_tokens": 15, "output": 7
    }  # fmt: skip
    assert json.loads(values["observation.cost_details"]) == {"total": 0.25}
    values = spans["query: Checking revenue"][1]
    assert (values["observation.type"], values["observation.input"]) == ("tool", "SELECT 1")
    assert (values["observation.level"], values["observation.status_message"]) == ("ERROR", "FixableQuery: no")
    assert values["observation.metadata.rows"] == 3


def test_the_request_goes_to_langfuse(langfuse, posted):
    sent(langfuse, posted, turn())
    assert posted[0].url == "http://localhost:3100/api/public/otel/v1/traces"
    assert posted[0].headers["Authorization"].startswith("Basic ")


def test_a_failed_turn(langfuse, posted):
    values = sent(langfuse, posted, turn(status="failed", failure=FailureReason.database_down))["turn"][1]
    assert values["trace.tags"] == ["K7M2QX", "failed", "database_down"]
    assert values["observation.level"] == "ERROR" and values["observation.metadata.failure"] == "database_down"


def test_an_unknown_price_is_not_zero(langfuse, posted):
    """Also when the message was refused, so that only the safety check used a model."""
    detail = {"input_tokens": 5, "output_tokens": 1, "cost_usd": None}
    check = Step(kind="safety check", name="new-model", detail=detail)
    spans = sent(langfuse, posted, turn(steps=[check], model=None, cost_usd=None, status="refused"))
    assert spans["turn"][1]["observation.metadata.cost_usd"] == "unknown"
    values = spans["safety check: new-model"][1]
    assert values["observation.metadata.cost_usd"] == "unknown" and "observation.cost_details" not in values


# Never in the way


@pytest.mark.parametrize("missing", LANGFUSE)
async def test_not_set_up(make, posted, missing):
    assistant = make(HELLO, **LANGFUSE | {missing: None})
    assert (await assistant.send(assistant.start("ceo"), "Hi")).status == "ok"
    assistant.close()
    assert assistant._sender is None and posted == []


def test_problems_are_logged_once_per_outage(caplog):
    failed, ok = SpanExportResult.FAILURE, SpanExportResult.SUCCESS
    exporter = Exporter(ConnectionError(f"{MESSAGE} sk-lf-hidden-value"), failed, ok, failed)
    sender = Sender(exporter)
    for _ in range(4):
        sender.send(turn())
    assert sender.close() and exporter.calls == 4 and sender.lost == 3  # it goes on after a failure
    assert [record.levelname for record in caplog.records] == ["WARNING", "WARNING"]
    assert MESSAGE not in caplog.text and "hidden" not in caplog.text


def test_wrong_keys(langfuse, posted, caplog):
    caplog.set_level(logging.DEBUG)
    posted.status = 401
    sent(langfuse, posted, turn())
    [record] = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert "its keys are wrong" in record.message
    assert not any(text in caplog.text for text in ("hidden", "private reply", MESSAGE))


def test_a_hanging_langfuse_delays_nothing(caplog, monkeypatch):
    monkeypatch.setattr(export, "_MAX_WAITING", 2)
    exporter = Exporter(hang=True)
    sender = Sender(exporter)
    sender.send(turn())
    assert exporter.started.wait(5)
    start = time.monotonic()
    for _ in range(3):  # two wait, one is too many
        sender.send(turn())
    assert time.monotonic() - start < 0.5
    assert caplog.text.count("too many are waiting") == 1 and MESSAGE not in caplog.text

    start = time.monotonic()
    assert not sender.close(0.2) and time.monotonic() - start < 1
    sender.send(turn())  # after closing: ignored
    exporter.release.set()
    assert sender.close() and exporter.calls == 3


@pytest.mark.parametrize("hang", [True, False])
async def test_the_local_file_is_written_when_sending_does_not_work(make, monkeypatch, hang):
    exporter = Exporter(ConnectionError(), hang=hang)
    monkeypatch.setattr(export, "OTLPSpanExporter", lambda **kwargs: exporter)
    assistant = make(HELLO, **LANGFUSE)
    start = time.monotonic()
    result = await assistant.send(assistant.start("ceo"), "Hi")
    assert result.status == "ok" and time.monotonic() - start < 10  # it hangs for 20
    assert [record.code for record in read_records(assistant._settings.trace_path)] == [result.code]
    exporter.release.set()
    assistant.close()
    assert exporter.calls == 1


# No private data


async def test_no_private_data_keys_or_rows_are_sent(make, fake_runner, posted):
    message = (
        "Did Greta Lindqvist (greta.l@example.com, 12 Baker Street, key sk-ant-api03-abcdefgh12345678) buy jeans? "
        "My other key is sk-lf-1234abcd-0000."
    )
    error = "Bad value: Greta Lindqvist, marco.rossi@example.com, 48 Garden Avenue, AIzaSyA1234567890abcdefghijk"
    fake_runner.results = [api.BadRequest(error), pd.DataFrame({"category": ["Row-value-1"], "revenue": [98765.25]})]
    assistant = make(QUERY, QUERY, {"kind": "answer", "text": "Jeans sold best."}, **LANGFUSE)
    result = await assistant.send(assistant.start("ceo"), message)
    assistant.close()

    [request] = posted
    text = request.body.decode("utf-8", "replace")
    for private in (
        "Greta", "Lindqvist", "greta.l", "Baker", "sk-ant", "sk-lf", "abcdefgh",
        "marco.rossi", "Garden", "AIza", "Row-value", "98765",
    ):  # fmt: skip
        assert private not in text, private
    spans = spans_of(request)
    local = read_records(assistant._settings.trace_path)[0]
    assert len(spans) >= 6 and result.code in text and "Jeans sold best." in text and "[NAME_1]" in text
    assert spans["turn"][0].trace_id.hex() == local.turn_id and local.steps[4].error
    assert spans["query: Checking revenue"][1]["observation.metadata.rows"] == 1


async def test_the_metadata_says_which_tone_applied_and_never_its_text(make, posted):
    secret = "Warm and direct, like a good colleague."
    assistant = make(HELLO, **LANGFUSE)
    assistant._store.add_company_tone("ceo", secret)
    assert (await assistant.send(assistant.start("ceo"), "Hi")).status == "ok"
    assistant.close()
    [request] = posted
    assert spans_of(request)["turn"][1]["observation.metadata.tone"] == "company v1"
    assert secret.encode() not in request.body


def test_a_turn_without_a_tone_has_none_in_the_metadata(langfuse, posted):
    assert "observation.metadata.tone" not in sent(langfuse, posted, turn())["turn"][1]
