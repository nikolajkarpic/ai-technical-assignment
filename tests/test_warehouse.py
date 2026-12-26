import asyncio
import datetime as dt
import json
import logging
import subprocess
import sys
import threading
import time
from decimal import Decimal
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import requests
from google.api_core import exceptions as api
from google.auth import exceptions as auth
from google.auth.credentials import AnonymousCredentials
from google.cloud import bigquery

from assistant.config import ROOT
from assistant.data import warehouse as module
from assistant.data.sql_guard import MAX_ROWS, ForbiddenQuery
from assistant.data.warehouse import DatabaseDown, FixableQuery, QueryTimeout, TooMuchData, Warehouse
from assistant.models import FailureReason
from bigquery_runner import BigQueryRunner

SQL = "SELECT brand FROM products"
SECRET = "jane.doe@example.com"
URL = "POST https://bigquery.googleapis.com/bigquery/v2/projects/test-project/jobs?prettyPrint=false: "


def mask(text):
    return text.replace(SECRET, "[EMAIL]")


def failed(kind, reason, message):
    """An error as the API returns it when a job is created."""
    return kind(URL + message, errors=[{"message": message, "reason": reason}])


def job_failed(kind, reason, message):
    """An error as the library builds it for a job that failed while running."""
    tail = f"; reason: {reason}, location: query, message: {message}\n\nLocation: US\nJob ID: 1234-abcd\n"
    return kind(message + tail, errors=[{"message": message, "reason": reason}])


UNAVAILABLE = failed(api.ServiceUnavailable, "backendError", "Visibility check was unavailable.")
BAD_COLUMN = failed(api.BadRequest, "invalidQuery", "Unrecognized name: foo; Did you mean food? at [3:5]")


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    monkeypatch.setattr(module, "_RETRY_WAITS", (0, 0))


@pytest.fixture
def warehouse(fake_runner, settings):
    return Warehouse(fake_runner, settings, mask)


async def problem(warehouse, scope, kind, sql=SQL, timeout_s=5):
    with pytest.raises(kind) as caught:
        await warehouse.run(sql, scope, timeout_s)
    assert type(caught.value) is kind
    assert not isinstance(caught.value.__context__, api.GoogleAPIError)  # the raw error is not attached
    return caught.value


async def test_runs_the_guarded_query(warehouse, fake_runner, diesel):
    fake_runner.dry_runs = [12345]
    fake_runner.results = [pd.DataFrame({"brand": ["Diesel"]})]
    result = await warehouse.run(SQL, diesel, 5)
    assert result.model_dump() == {
        "columns": ["brand"], "rows": [["Diesel"]], "total_rows": 1, "truncated": False, "bytes_scanned": 12345,
    }  # fmt: skip
    assert fake_runner.dry_run_sql == fake_runner.executed
    assert "'Diesel'" in fake_runner.executed[0]


async def test_guard_errors(warehouse, fake_runner, diesel):
    await problem(warehouse, diesel, ForbiddenQuery, "DELETE FROM products WHERE TRUE")
    await problem(warehouse, diesel, FixableQuery, "SELECT FROM WHERE")
    assert fake_runner.dry_run_sql == []


def test_limits_reach_every_job(settings, monkeypatch):
    """With the real client and the real runner: what is sent to BigQuery."""
    runner = BigQueryRunner.__new__(BigQueryRunner)
    runner.client = bigquery.Client(project="test-project", credentials=AnonymousCredentials())
    runner.dataset_id = "a.b"
    sent = []

    def send(retry, **request):
        sent.append(request["data"]["configuration"])
        raise api.BadRequest("stop here")

    monkeypatch.setattr(runner.client, "_call_api", send)
    warehouse = Warehouse(runner, settings, mask)
    for call in (runner.execute_query, warehouse._dry_run):
        with pytest.raises(api.BadRequest):
            call("SELECT 1")
    for configuration in sent:
        assert configuration["query"]["maximumBytesBilled"] == str(settings.max_bytes_per_query)
        assert configuration["jobTimeoutMs"] == "100000"
    assert [configuration.get("dryRun") for configuration in sent] == [None, True]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (BAD_COLUMN, "Unrecognized name: foo; Did you mean food?"),
        (job_failed(api.BadRequest, "invalidQuery", "division by zero: 1 / 0"), "division by zero: 1 / 0"),
        (api.BadRequest(URL + "No matching signature at [1:2]"), "No matching signature"),
        (failed(api.BadRequest, "invalidQuery", f"Bad int64 value: {SECRET}"), "Bad int64 value: [EMAIL]"),
        (failed(api.BadRequest, "invalid", "Bad table test-project:x.y"), "Bad table [project]:x.y"),
        (failed(api.BadRequest, "invalidQuery", "x" * 900), "x" * 300),
        (
            job_failed(api.BadRequest, "resourcesExceeded", "Resources exceeded during query execution"),
            "The query needs too many resources. Simplify it or narrow the period.",
        ),
    ],
)
async def test_errors_the_model_can_fix(warehouse, fake_runner, diesel, error, expected):
    fake_runner.results = [error]
    found = await problem(warehouse, diesel, FixableQuery)
    assert str(found) == expected
    assert found.reason == FailureReason.bad_sql
    assert len(fake_runner.executed) == 1


async def test_wrong_sql_is_never_executed(warehouse, fake_runner, diesel):
    fake_runner.dry_runs = [BAD_COLUMN]
    await problem(warehouse, diesel, FixableQuery)
    assert fake_runner.executed == []


async def test_failing_mask_hides_everything(fake_runner, settings, diesel):
    def broken(text):
        raise RuntimeError(text)

    warehouse = Warehouse(fake_runner, settings, broken)
    fake_runner.results = [BAD_COLUMN, pd.DataFrame({"x": [SECRET]})]
    assert str(await problem(warehouse, diesel, FixableQuery)) == "The query is not valid."
    assert (await warehouse.run(SQL, diesel, 5)).rows == [["[hidden]"]]


async def test_too_much_data(warehouse, fake_runner, diesel, settings):
    fake_runner.dry_runs = [settings.max_bytes_per_query + 1]
    found = await problem(warehouse, diesel, TooMuchData)
    assert "500 MB" in str(found) and "Narrow the period" in str(found)
    assert found.reason == FailureReason.limit_reached
    assert fake_runner.executed == []

    message = "Query exceeded limit for bytes billed: 1000000. 10485760 or higher required."
    fake_runner.results = [job_failed(api.InternalServerError, "bytesBilledLimitExceeded", message)]
    await problem(warehouse, diesel, TooMuchData)
    assert len(fake_runner.executed) == 1


@pytest.mark.parametrize(
    "error",
    [
        UNAVAILABLE,
        api.InternalServerError("internal"),
        api.BadGateway("bad gateway"),
        api.GatewayTimeout("Deadline exceeded"),
        api.TooManyRequests("slow down"),
        failed(api.Forbidden, "rateLimitExceeded", "Exceeded rate limits: too many api requests per user"),
        api.RetryError("Timeout of 600.0s exceeded", cause=api.ServiceUnavailable("down")),
        ConnectionResetError("reset"),
        TimeoutError("read"),
        requests.exceptions.ConnectionError("no route"),
        requests.exceptions.ReadTimeout("read timed out"),
        auth.TransportError("no route"),
    ],
)
async def test_temporary_errors_are_retried_twice(warehouse, fake_runner, diesel, error):
    fake_runner.dry_runs = [error, error]
    await warehouse.run(SQL, diesel, 5)
    assert len(fake_runner.dry_run_sql) == 3

    fake_runner.results = [error] * 4
    fake_runner.executed.clear()
    found = await problem(warehouse, diesel, DatabaseDown)
    assert found.reason == FailureReason.database_down
    assert len(fake_runner.executed) == 3


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (auth.DefaultCredentialsError("Your default credentials were not found."), "login"),
        (auth.RefreshError("Reauthentication is needed.", {"error": "invalid_grant"}), "login"),
        (failed(api.Forbidden, "accessDenied", "Access Denied: Project test-project: no permission"), "refused"),
        (failed(api.Forbidden, "quotaExceeded", "Quota exceeded: free query bytes scanned"), "quota"),
        (failed(api.NotFound, "notFound", "Not found: Project test-project"), "not found"),
        (ValueError(f"surprise {SECRET}"), "unexpected"),
    ],
)
async def test_errors_that_do_not_go_away(warehouse, fake_runner, diesel, error, expected, caplog):
    fake_runner.dry_runs = [error]
    found = await problem(warehouse, diesel, DatabaseDown)
    assert expected in str(found) and "test-project" not in str(found)
    assert len(fake_runner.dry_run_sql) == 1
    assert SECRET not in caplog.text

    fake_runner.dry_runs = [error]
    with pytest.raises(DatabaseDown, match=expected):
        await warehouse.check_connection()


async def test_check_connection(warehouse, fake_runner):
    await warehouse.check_connection()
    assert fake_runner.dry_run_sql == [f"SELECT id FROM `{fake_runner.dataset_id}.products` LIMIT 1"]
    assert fake_runner.executed == []

    fake_runner.dry_runs = [failed(api.BadRequest, "invalid", "ProjectId must be non-empty")]
    with pytest.raises(DatabaseDown, match="GOOGLE_CLOUD_PROJECT"):
        await warehouse.check_connection()


async def test_breaker(warehouse, fake_runner, diesel):
    now = 1000.0
    warehouse._clock = lambda: now

    async def fail(error=UNAVAILABLE, kind=DatabaseDown):
        # During execution, so a successful dry run in between must not reset the count.
        fake_runner.results = [error] * 3
        await problem(warehouse, diesel, kind)

    await fail()
    await fail()
    await fail(BAD_COLUMN, FixableQuery)  # BigQuery answers, so the count starts again
    await fail()
    await fail()
    assert warehouse._blocked_until == 0
    await fail()

    fake_runner.results = []
    fake_runner.dry_run_sql.clear()
    await problem(warehouse, diesel, DatabaseDown)
    now += 59
    await problem(warehouse, diesel, DatabaseDown)
    assert fake_runner.dry_run_sql == []

    now += 2
    await fail()  # still down: blocked again at once
    fake_runner.results = []
    await problem(warehouse, diesel, DatabaseDown)
    now += 61
    await warehouse.run(SQL, diesel, 5)
    await fail()
    fake_runner.results = []
    await warehouse.run(SQL, diesel, 5)


async def test_timeout(warehouse, fake_runner, diesel, monkeypatch):
    release = threading.Event()
    fake_runner.execute_query = lambda sql: release.wait(5)
    started = time.monotonic()
    found = await problem(warehouse, diesel, QueryTimeout, timeout_s=0.05)
    release.set()
    assert time.monotonic() - started < 1
    assert found.reason == FailureReason.limit_reached

    monkeypatch.setattr(module, "_RETRY_WAITS", (5, 5))  # the waits count as well
    fake_runner.dry_runs = [UNAVAILABLE]
    await problem(warehouse, diesel, QueryTimeout, timeout_s=0.05)


async def test_timeout_on_the_server(warehouse, fake_runner, diesel):
    message = "Job execution was cancelled: Job timed out after 100s"
    fake_runner.results = [job_failed(api.GoogleAPICallError, "stopped", message)]
    await problem(warehouse, diesel, QueryTimeout)


async def test_cancellation_passes_through(warehouse, fake_runner, diesel):
    started, release = threading.Event(), threading.Event()

    def execute(sql):
        started.set()
        release.wait(5)

    fake_runner.execute_query = execute
    task = asyncio.create_task(warehouse.run(SQL, diesel, 5))
    await asyncio.to_thread(started.wait, 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    release.set()


async def test_runner_logs_are_dropped(settings, diesel, caplog):
    def query(sql, job_config=None, **kwargs):
        if job_config:
            return SimpleNamespace(total_bytes_processed=1)
        raise failed(api.BadRequest, "invalidQuery", f"Bad int64 value: {SECRET}")

    runner = BigQueryRunner.__new__(BigQueryRunner)
    runner.client, runner.dataset_id = SimpleNamespace(query=query), "a.b"
    caplog.set_level(logging.DEBUG)
    warehouse = Warehouse(runner, settings, mask)
    Warehouse(runner, settings, mask)
    await problem(warehouse, diesel, FixableQuery)
    logging.info("root message from elsewhere")
    logging.getLogger("other").info("message from another module")
    assert "BigQuery execution failed" not in caplog.text and SECRET not in caplog.text
    assert "root message from elsewhere" in caplog.text and "message from another module" in caplog.text
    assert logging.getLogger().filters.count(module._not_from_runner) == 1


async def test_conversion(warehouse, fake_runner, diesel):
    stamp = pd.Timestamp("2026-01-02T03:04:05Z")
    values = [
        (np.int64(7), 7),
        (np.float64(1.23456789), 1.234568),
        (np.bool_(True), True),
        (float("nan"), None),
        (float("inf"), None),
        (pd.NA, None),
        (pd.NaT, None),
        (None, None),
        (Decimal("12.3456789"), 12.345679),
        (Decimal("NaN"), None),
        (stamp, "2026-01-02T03:04:05+00:00"),
        (dt.date(2026, 1, 2), "2026-01-02"),
        (dt.time(3, 4), "03:04:00"),
        (b"abc", "[binary]"),
        (f"by {SECRET}", "by [EMAIL]"),
        (np.array(["2026-01-02"], dtype="datetime64[ns]"), ["2026-01-02T00:00:00"]),
        (np.array([], dtype=object), []),
        ([{"who": SECRET, "n": np.int64(1), "x": [None, 0.1234567]}], [{"who": "[EMAIL]", "n": 1, "x": [None, 0.123457]}]),
    ]
    cells = np.empty((1, len(values)), dtype=object)
    for i, (value, _) in enumerate(values):
        cells[0, i] = value
    fake_runner.results = [pd.DataFrame(cells, columns=["same"] * len(values))]
    result = await warehouse.run(SQL, diesel, 5)
    assert result.columns == ["same"] * len(values)
    assert result.rows == [[expected for _, expected in values]]
    json.dumps(result.rows, allow_nan=False)


async def test_typed_columns(warehouse, fake_runner, diesel):
    frame = pd.DataFrame({"n": pd.array([1, None], dtype="Int64"), "at": pd.to_datetime(["2026-01-02", None])})
    fake_runner.results = [frame]
    assert (await warehouse.run(SQL, diesel, 5)).rows == [[1, "2026-01-02T00:00:00"], [None, None]]


@pytest.mark.parametrize(("count", "shown", "truncated"), [(0, 0, False), (100, 100, False), (101, 100, True), (MAX_ROWS, 100, True)])
async def test_rows(warehouse, fake_runner, diesel, count, shown, truncated):
    fake_runner.results = [pd.DataFrame({"n": range(count)})]
    result = await warehouse.run(SQL, diesel, 5)
    assert (len(result.rows), result.total_rows, result.truncated) == (shown, count, truncated)


async def test_long_texts_and_lists_are_cut(warehouse, fake_runner, diesel):
    text = "x" * 990 + " " + SECRET + "y" * 500  # the cut must not leave half of a private value
    nested = [{"ids": list(range(300_000))}] * 60
    fake_runner.results = [pd.DataFrame({"t": [text], "l": [np.arange(51)], "n": [nested], "huge": ["z" * 5_000_000]})]
    [[t, items, n, huge]] = (await warehouse.run(SQL, diesel, 5)).rows
    assert t.endswith("[rest of the text left out]") and "jane" not in t and len(t) < 1050
    assert items == [*range(50), "[1 more items left out]"]
    assert n[0]["ids"][-1] == "[299,950 more items left out]" and len(n) == 51
    assert len(huge) < 1050


async def test_total_size(warehouse, fake_runner, diesel):
    fake_runner.results = [pd.DataFrame({"t": ["x" * 990] * 60})]
    result = await warehouse.run(SQL, diesel, 5)
    assert (len(result.rows), result.total_rows, result.truncated) == (30, 60, True)
    fake_runner.results = [pd.DataFrame({f"c{i}": ["x" * 990] for i in range(40)})]
    assert "One row of the result is too large" in str(await problem(warehouse, diesel, FixableQuery))


@pytest.fixture
def hanging(fake_runner):
    """Every query hangs until the end of the test."""
    release = threading.Event()
    fake_runner.execute_query = lambda sql: release.wait(20)
    yield
    release.set()


async def test_hanging_calls_open_the_breaker(warehouse, fake_runner, diesel, hanging, monkeypatch):
    for _ in range(3):  # little time was left in the turn: says nothing about BigQuery
        await problem(warehouse, diesel, QueryTimeout, timeout_s=0.02)
    task = asyncio.create_task(warehouse.run(SQL, diesel, 5))
    await asyncio.sleep(0.05)
    task.cancel()  # the user's stop
    await asyncio.gather(task, return_exceptions=True)
    assert warehouse._failures == 0
    monkeypatch.setattr(module, "_HANG_S", 0.02)
    for _ in range(3):
        await problem(warehouse, diesel, QueryTimeout, timeout_s=0.02)
    fake_runner.dry_run_sql.clear()
    await problem(warehouse, diesel, DatabaseDown)
    assert fake_runner.dry_run_sql == []


async def test_all_threads_busy_fails_quickly(warehouse, fake_runner, diesel, hanging):
    for _ in range(module._THREADS):
        await problem(warehouse, diesel, QueryTimeout, timeout_s=0.2)  # enough to get past the dry run
    started = time.monotonic()
    await problem(warehouse, diesel, DatabaseDown, timeout_s=10)
    assert time.monotonic() - started < 1
    assert warehouse._failures == 0
    assert await asyncio.wait_for(asyncio.to_thread(lambda: "free"), 1) == "free"  # the shared pool is not touched


async def test_threads_are_given_back(warehouse, fake_runner, diesel):
    for _ in range(module._THREADS + 1):
        await warehouse.run(SQL, diesel, 5)
        fake_runner.results = [BAD_COLUMN]
        await problem(warehouse, diesel, FixableQuery)


def test_a_hanging_call_does_not_keep_the_process_alive():
    code = """if True:
        import asyncio, time
        from assistant.config import Settings
        from assistant.data.warehouse import QueryTimeout, Warehouse
        from assistant.models import Scope
        from tests.conftest import FakeRunner
        runner = FakeRunner()
        runner.execute_query = lambda sql: time.sleep(60)
        warehouse = Warehouse(runner, Settings(_env_file=None), str)
        try:
            asyncio.run(warehouse.run("SELECT 1", Scope(user_id="x", name="x", all_brands=True), 0.1))
        except QueryTimeout:
            print("timeout")
    """
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert (done.returncode, done.stdout.strip(), done.stderr) == (0, "timeout", "")


@pytest.mark.parametrize("column", ["email", "Last_Name", "user_geom", "distribution_center_geom"])
async def test_private_columns_are_refused(warehouse, fake_runner, diesel, column):
    fake_runner.results = [pd.DataFrame({"id": [1], column: [SECRET]})]
    with pytest.raises(ForbiddenQuery) as caught:
        await warehouse.run(SQL, diesel, 5)
    assert SECRET not in str(caught.value)
