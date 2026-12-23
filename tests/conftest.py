"""Shared test helpers: network guard, demo scopes, a fake BigQuery runner and scripted models."""

import asyncio
import socket
import sys
import time
from types import SimpleNamespace

import jwt
import pandas as pd
import pydantic_ai.models
import pytest
from pydantic import SecretStr
from pydantic_ai.messages import ModelMessagesTypeAdapter, ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from assistant.config import ROOT, Settings, load_scope

# pytest loads this file as `conftest`; without this, `tests.conftest` would be a second copy.
sys.modules.setdefault("tests.conftest", sys.modules[__name__])

_SECRET_VARS = (
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "ANTHROPIC_API_KEY",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "WEB_JWT_SECRET",
    "LANGFUSE_BASE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
)
WEB_SECRET = SecretStr("test-secret-" + "x" * 32)


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", help="run tests that call real models and BigQuery")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--live"):
        return
    skip = pytest.mark.skip(reason="live test: run pytest with --live")
    for item in items:
        if item.get_closest_marker("live"):
            item.add_marker(skip)


def _guard(real):
    def connect(sock, *args):
        # socketpair() connects over loopback on platforms without AF_UNIX pairs.
        caller = sys._getframe(1).f_code.co_name
        if sock.family == getattr(socket, "AF_UNIX", None) or "socketpair" in caller:
            return real(sock, *args)
        raise RuntimeError(f"Network is blocked in tests (mark the test `live`): {args[-1]!r}")

    return connect


@pytest.fixture(autouse=True)
def _no_real_use(request, monkeypatch):
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.setattr(pydantic_ai.models, "ALLOW_MODEL_REQUESTS", False)
    for name in _SECRET_VARS:
        monkeypatch.delenv(name, raising=False)
    # ponytail: Python sockets only; gRPC's C sockets are not covered.
    for method in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, method, _guard(getattr(socket.socket, method)))


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        gemini_api_key="test-key",
        google_cloud_project="test-project",
        use_golden_bucket=False,  # the tests of the bucket turn it on
        database_path=tmp_path / "test.db",
        trace_path=tmp_path / "traces.jsonl",
    )


def _demo_scope(user_id):
    return load_scope(user_id, Settings(_env_file=None, executives_path=ROOT / "executives.toml"))


@pytest.fixture
def ceo():
    return _demo_scope("ceo")


@pytest.fixture
def diesel():
    return _demo_scope("diesel_manager")


@pytest.fixture
def ck():
    return _demo_scope("calvin_klein_manager")


@pytest.fixture
def signed():
    """Request headers with a token for a scope, as the web server signs it."""

    def headers(scope, **changes):
        now = int(time.time())
        claims = {"iss": "retail-web", "aud": "retail-agent-api", "sub": scope.user_id, "name": scope.name}
        claims |= {"all_brands": scope.all_brands, "brands": list(scope.brands), "iat": now, "exp": now + 60}
        token = jwt.encode(claims | changes, WEB_SECRET.get_secret_value(), algorithm="HS256")
        return {"Authorization": f"Bearer {token}"}

    return headers


def _next(script, default):
    item = script.pop(0) if script else default
    if isinstance(item, BaseException):
        raise item
    return item


class FakeRunner:
    """Stands in for BigQueryRunner. Fill `results` and `dry_runs`; read `executed` and `dry_run_sql`."""

    dataset_id = "bigquery-public-data.thelook_ecommerce"

    def __init__(self):
        self.results = []
        self.dry_runs = []
        self.executed = []
        self.dry_run_sql = []
        self.client = SimpleNamespace(default_query_job_config=None, query=self._dry_run)

    def _dry_run(self, sql, job_config=None, **kwargs):
        self.dry_run_sql.append(sql)
        size = _next(self.dry_runs, 1000)
        return SimpleNamespace(total_bytes_processed=size, result=lambda *a, **k: [])

    def execute_query(self, sql):
        self.executed.append(sql)
        return _next(self.results, pd.DataFrame())


@pytest.fixture
def fake_runner():
    return FakeRunner()


def _strings(value):
    """Every key and leaf as plain text, so that JSON escaping cannot hide a private value."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif value is not None:
        yield str(value)


def _received(messages, info):
    dumped = ModelMessagesTypeAdapter.dump_python(messages, mode="json")
    # Local bookkeeping that is never sent; its digits would upset "not in" assertions.
    for entry in [*dumped, *(part for message in dumped for part in message["parts"])]:
        for key in ("timestamp", "run_id", "conversation_id", "metadata"):
            entry.pop(key, None)
    tools = [
        [tool.name, tool.description, tool.parameters_json_schema]
        for tool in (*info.function_tools, *info.output_tools)
    ]
    return "\n".join(_strings([info.instructions, dumped, tools]))


def scripted_model(*steps, seen=None):
    """A FunctionModel that plays `steps`, one per model request.

    dict: call of the output tool. (name, args): tool call. List of those: several calls.
    Exception: raised. float: sleep, then go on with the next step in the same request.
    """
    remaining = list(steps)
    calls = 0

    async def play(messages, info):
        nonlocal calls
        if seen is not None:
            seen.append(_received(messages, info))
        while remaining and isinstance(remaining[0], float):
            await asyncio.sleep(remaining.pop(0))
        if not remaining:
            raise AssertionError(f"scripted_model: all {len(steps)} steps are used up, but the model was called again")
        step = remaining.pop(0)
        if isinstance(step, BaseException):
            raise step
        if isinstance(step, dict):
            if len(info.output_tools) != 1:
                names = [tool.name for tool in info.output_tools]
                raise AssertionError(f"scripted_model: a dict step needs exactly one output tool, got {names}")
            step = (info.output_tools[0].name, step)
        parts = []
        for name, args in step if isinstance(step, list) else [step]:
            calls += 1
            parts.append(ToolCallPart(name, args, tool_call_id=f"call_{calls}"))
        return ModelResponse(parts=parts)

    return FunctionModel(play)
