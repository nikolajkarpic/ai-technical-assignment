"""Runs guarded queries through the client's runner and sorts everything that can go wrong.

Order: guard, free dry run, execution, conversion. Error texts and values are masked before they leave.
"""

import asyncio
import datetime as dt
import logging
import math
import re
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd
import requests
from google.api_core import exceptions as api
from google.auth import exceptions as auth
from google.cloud.bigquery import QueryJobConfig

from assistant.config import Settings
from assistant.data import sql_guard
from assistant.models import FailureReason, QueryResult, Scope

logger = logging.getLogger(__name__)

SHOWN_ROWS = 20
_RETRY_WAITS = (0.5, 1.0)
_REQUEST_TIMEOUT_S = 15
_CONNECTION_CHECK_S = 45
_BREAKER_FAILURES = 3
_BREAKER_PAUSE_S = 60
_PRIVATE_COLUMNS = frozenset(
    """first_name last_name email street_address postal_code latitude longitude user_geom
    distribution_center_geom""".split()
)
_TEMPORARY = (
    api.ServerError, api.TooManyRequests, auth.TransportError, requests.RequestException,
    ConnectionError, TimeoutError,
)  # fmt: skip
_TEMPORARY_REASONS = ("rateLimitExceeded", "jobRateLimitExceeded", "backendError", "internalError")


class QueryProblem(Exception):
    """The text is short, masked and safe to give to the model."""

    reason: FailureReason


class FixableQuery(QueryProblem):
    """The model can correct the query."""

    reason = FailureReason.bad_sql


class TooMuchData(FixableQuery):
    reason = FailureReason.limit_reached


class DatabaseDown(QueryProblem):
    reason = FailureReason.database_down


class QueryTimeout(QueryProblem):
    reason = FailureReason.limit_reached


def _not_from_runner(record: logging.LogRecord) -> bool:
    return not record.pathname.endswith("bigquery_runner.py")


# The client's runner logs raw error texts, which can contain private values, directly on the root logger.
# Filters on a logger do not see records from other loggers. Adding the same filter twice has no effect.
logging.getLogger().addFilter(_not_from_runner)


class Warehouse:
    def __init__(self, runner, settings: Settings, mask: Callable[[str], str]):
        self._runner = runner
        self._mask = mask
        self._max_bytes = settings.max_bytes_per_query
        self._project = getattr(runner.client, "project", None) or settings.google_cloud_project
        self._clock = time.monotonic
        self._failures = 0  # temporary outages in a row
        self._blocked_until = 0.0
        # The runner's plain client.query(sql) picks these up. The job timeout is the longest that any query
        # may take: a shorter timeout_s ends our waiting, and this ends the job on the server.
        runner.client.default_query_job_config = QueryJobConfig(
            maximum_bytes_billed=self._max_bytes, job_timeout_ms=int(settings.query_phase_s * 1000)
        )

    async def run(self, sql: str, scope: Scope, timeout_s: float) -> QueryResult:
        try:
            safe_sql = sql_guard.guard(sql, scope, self._runner.dataset_id)
        except sql_guard.InvalidSql as error:
            raise FixableQuery(self._clean(str(error))) from None

        # On a timeout or cancellation the thread may finish in the background. Its result is dropped.
        try:
            async with asyncio.timeout(timeout_s):
                size = await self._call(self._dry_run, safe_sql)
                if size > self._max_bytes:
                    self._failures = 0
                    raise self._too_much_data()
                frame = await self._call(self._runner.execute_query, safe_sql)
                self._failures = 0
                # Also in a thread, because masking many values takes a while.
                return await asyncio.to_thread(self._convert, frame, size)
        except TimeoutError:
            raise QueryTimeout("The query took too long and was stopped.") from None

    async def check_connection(self) -> None:
        sql = f"SELECT id FROM `{self._runner.dataset_id}.products` LIMIT 1"
        try:
            async with asyncio.timeout(_CONNECTION_CHECK_S):
                await self._call(self._dry_run, sql)
        except TimeoutError:
            raise DatabaseDown("BigQuery did not answer in time. Check the network connection.") from None
        except FixableQuery:  # our own query is fine; BigQuery reports an unknown project like this
            raise DatabaseDown("BigQuery did not accept the project. Check GOOGLE_CLOUD_PROJECT.") from None

    def _dry_run(self, sql: str) -> int:
        # Without the library's own retries, which go on for 10 minutes and would hide an outage from us.
        # The runner's execute_query still has them, but only the time limit matters there.
        job = self._runner.client.query(
            sql,
            job_config=QueryJobConfig(dry_run=True, use_query_cache=False),
            retry=None,
            job_retry=None,
            timeout=_REQUEST_TIMEOUT_S,
        )
        return job.total_bytes_processed or 0

    async def _call(self, function: Callable[[str], Any], sql: str) -> Any:
        """Run a blocking call in a thread, with retries for temporary errors."""
        if self._clock() < self._blocked_until:
            raise DatabaseDown("BigQuery is not available right now. Try again in a minute.")
        for wait in (*_RETRY_WAITS, None):
            try:
                return await asyncio.to_thread(function, sql)
            except Exception as error:
                problem = self._sort(error)
            # Raised outside `except`, so that the raw error is not attached to ours.
            if problem is not None:
                if isinstance(problem, FixableQuery):
                    self._failures = 0  # BigQuery answered
                raise problem
            if wait is not None:
                await asyncio.sleep(wait)
        self._failures += 1
        if self._failures >= _BREAKER_FAILURES:
            self._blocked_until = self._clock() + _BREAKER_PAUSE_S
        raise DatabaseDown("BigQuery is not available right now, also after several attempts.")

    def _sort(self, error: Exception) -> QueryProblem | None:
        """Turn an error into one of ours. None means temporary."""
        if isinstance(error, api.RetryError) and error.cause:
            error = error.cause
        details = getattr(error, "errors", None)
        first = details[0] if details and isinstance(details[0], dict) else {}
        reason, text = first.get("reason"), str(error)

        # By reason first: the library turns every reason it does not know into a 500 error.
        if reason == "bytesBilledLimitExceeded" or "bytesBilledLimitExceeded" in text:
            return self._too_much_data()
        if reason == "timeout" or "Job timed out" in text:
            return QueryTimeout("The query took too long and was stopped.")
        if reason in ("resourcesExceeded", "responseTooLarge"):
            return FixableQuery("The query needs too many resources. Simplify it or narrow the period.")
        if reason == "quotaExceeded" or "quotaExceeded" in text:
            return DatabaseDown("The BigQuery quota of this Google Cloud project is used up.")
        if reason in _TEMPORARY_REASONS or isinstance(error, _TEMPORARY):
            return None
        if isinstance(error, (auth.GoogleAuthError, api.Unauthorized)):
            return DatabaseDown("The Google Cloud login is missing or has expired.")
        if isinstance(error, api.Forbidden):
            return DatabaseDown(
                "Access to BigQuery was refused. Check that GOOGLE_CLOUD_PROJECT is right and that this "
                "login may run BigQuery jobs in it."
            )
        if isinstance(error, api.NotFound):
            return DatabaseDown("The Google Cloud project or the dataset was not found. Check GOOGLE_CLOUD_PROJECT.")
        if isinstance(error, api.ClientError):
            return FixableQuery(self._clean(first.get("message") or error.message))
        logger.error("Unexpected BigQuery error: %s", type(error).__name__)
        return DatabaseDown("BigQuery failed in an unexpected way.")

    def _too_much_data(self) -> TooMuchData:
        return TooMuchData(
            f"The query would read more than the limit of {self._max_bytes / 1e6:,.0f} MB. "
            "Narrow the period or select fewer columns."
        )

    def _clean(self, text: str) -> str:
        generic = "The query is not valid."
        text = text.strip().partition("\n")[0]
        text = re.sub(r"^(?:\d{3} )?(?:[A-Z]+ )?https?://\S+: ", "", text)
        text = re.sub(r"(?:; reason:|\s*Job ID:).*", "", text)
        text = re.sub(r" at \[\d+:\d+\]", "", text)  # a position in our SQL, not in the model's
        if self._project:
            text = text.replace(self._project, "[project]")
        return self._masked(text, generic)[:300] or generic

    def _masked(self, text: str, fallback: str) -> str:
        try:
            return self._mask(text)
        except Exception as error:
            logger.error("Masking failed: %s", type(error).__name__)
            return fallback

    def _convert(self, frame: pd.DataFrame, size: int) -> QueryResult:
        columns = [str(column) for column in frame.columns]
        private = sorted(_PRIVATE_COLUMNS.intersection(column.lower() for column in columns))
        if private:  # the guard already prevents this; a harmless alias such as `email` is refused as well
            raise sql_guard.ForbiddenQuery(f"Private columns are not available: {', '.join(private)}.")
        rows = frame.head(SHOWN_ROWS).itertuples(index=False, name=None)
        return QueryResult(
            columns=columns,
            rows=[[self._plain(value) for value in row] for row in rows],
            total_rows=len(frame),
            truncated=len(frame) >= sql_guard.MAX_ROWS,
            bytes_scanned=size,  # the dry-run estimate: the runner does not expose the finished job
        )

    def _plain(self, value: Any) -> Any:
        """A JSON-safe copy of one value, with every text masked."""
        if isinstance(value, np.ndarray):
            value = list(pd.Series(value))  # not tolist(), which turns timestamps into numbers
        if isinstance(value, (list, tuple)):
            return [self._plain(item) for item in value]
        if isinstance(value, dict):
            return {str(key): self._plain(item) for key, item in value.items()}
        if isinstance(value, bytes):
            return "[binary]"
        if pd.isna(value):
            return None
        if isinstance(value, np.generic):
            value = value.item()
        if isinstance(value, (bool, int)):
            return value
        if isinstance(value, (float, Decimal)):
            return round(float(value), 6) if math.isfinite(value) else None
        if isinstance(value, (dt.date, dt.time)):  # datetime and Timestamp are dates too
            return value.isoformat()
        return self._masked(str(value), "[hidden]")
