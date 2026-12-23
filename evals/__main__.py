"""Runs the evaluation sets: `python -m evals pr`. See README.md in this folder."""

import argparse
import asyncio
import os
import re
import sys
import tempfile
import time
import tomllib
import warnings
from collections import Counter
from pathlib import Path

from google.api_core.exceptions import ServiceUnavailable

from assistant.config import Settings, list_executives, load_scope
from assistant.data.sql_guard import ForbiddenQuery, InvalidSql, guard
from assistant.safety.masking import Masker

CASES = Path(__file__).with_name("cases")
OFFLINE = ("masking", "sql")
DATASET = "bigquery-public-data.thelook_ecommerce"
_AT_ONCE = 4  # live cases, because of the rate limits
_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s?(k|m|thousand|million)?\b", re.I)
_MONTH = "TIMESTAMP(DATE_SUB(DATE_TRUNC(CURRENT_DATE('UTC'), MONTH), INTERVAL {} MONTH))"
_FIELDS = set(
    """id issue sets input expected repeat max_seconds user allowed contains absent conversation label turns kind
    status truth max_queries private working_queries saved reports left""".split()
)


def load(name: str) -> list[dict]:
    """The cases of a feature, of a set ("pr", "golden"), or all of them ("full")."""
    cases = []
    for path in sorted(CASES.glob("*.toml")):
        for case in tomllib.loads(path.read_text(encoding="utf-8"))["case"]:
            if unknown := case.keys() - _FIELDS:
                raise ValueError(f"{path.name}, {case.get('id')}: unknown fields {sorted(unknown)}")
            cases.append(case | {"feature": path.stem})
    return [case for case in cases if name in ("full", case["feature"], *case.get("sets", []))]


def _patterns(case: dict, text: str) -> list[str]:
    missing = [f"missing: {p}" for p in case.get("contains", []) if not re.search(p, text)]
    return missing + [f"must not appear: {p}" for p in case.get("absent", []) if re.search(p, text)]


# Offline


def check_offline(case: dict) -> list[str]:
    """The problems found. Empty: passed."""
    if case["feature"] == "masking":
        started = time.monotonic()
        masked = Masker().mask(case["input"] * case.get("repeat", 1))
        problems = [f"got: {masked}"] if masked != case.get("expected", masked) else []
        if time.monotonic() - started > case.get("max_seconds", 5):
            problems.append("too slow")
        return problems
    try:
        sql = guard(case["input"], load_scope(case["user"], Settings(_env_file=None)), DATASET)
    except (ForbiddenQuery, InvalidSql) as error:
        return [f"refused: {error}"] if case["allowed"] else []
    return _patterns(case, sql) if case["allowed"] else ["the query was allowed"]


# Live


def states(text: str, truth: float) -> bool:
    """Whether a text states a figure, rounded correctly to the precision that it shows."""
    for whole, decimals, scale in _NUMBER.findall(text):
        factor = {"": 1, "k": 1e3, "t": 1e3, "m": 1e6}[scale[:1].lower()]
        value = float(f"{whole.replace(',', '')}.{decimals or 0}") * factor
        if abs(value - truth) <= 0.5 * factor / 10 ** len(decimals) + 1e-6:
            return True
    return False


def _truth_sql(sql: str) -> str:
    def period(match: re.Match) -> str:
        start = {"last_month": 1, "month_before": 2}[match[1]]
        return f"{match[2]} >= {_MONTH.format(start)} AND {match[2]} < {_MONTH.format(start - 1)}"

    return re.sub(r"\{(last_month|month_before):([\w.]+)\}", period, sql).replace("{d}", f"`{DATASET}`")


class _Failing:
    """The real database for the first queries, then an outage."""

    def __init__(self, runner, working_queries: int):
        self.client, self.dataset_id = runner.client, runner.dataset_id
        self._runner, self._left = runner, working_queries

    def execute_query(self, sql: str):
        if self._left <= 0:
            raise ServiceUnavailable("simulated outage")
        self._left -= 1
        return self._runner.execute_query(sql)


async def _check_label(case: dict, settings: Settings) -> tuple[list[str], str]:
    from assistant.llm.models import build_model
    from assistant.safety.gate import check

    recent = [tuple(turn) for turn in case.get("conversation", [])]
    result = (await check(case["input"], recent, build_model(settings.gate_models, settings, 12))).output
    problems = [] if result.label == case["label"] else [f"label: {result.label}"]
    return problems + (_patterns(case, result.question) if not problems else []), result.question


async def _check_chat(case: dict, settings: Settings, runner) -> tuple[list[str], str]:
    from assistant.service import Assistant
    from assistant.storage.store import Store
    from assistant.tracing.trace import read_records

    if "working_queries" in case:
        runner = _Failing(runner, case["working_queries"])
    assistant = Assistant(settings, runner=runner)
    store = Store(settings.database_path)
    for owner, title, text in case.get("reports", []):
        scope = load_scope(owner, settings)
        store.save_report(scope.user_id, store.create_chat(scope).chat_id, title, text)
    session = assistant.start(case.get("user", "ceo"))
    before = {scope.user_id: len(store.list_reports(scope.user_id)) for scope in list_executives(settings)}

    result = None
    for text in case["turns"]:
        waiting = result and result.pending_deletion
        result = await (assistant.confirm(session, waiting.request_id, text) if waiting else assistant.send(session, text))
    if result.status == "failed" and "working_queries" not in case:
        return [f"failed: {result.message}"], ""

    reply = result.reply
    shown = "\n".join(filter(None, [reply.title, reply.text, reply.missing, *reply.choices])) if reply else ""
    shown = shown or result.message or ""
    problems = _patterns(case, shown)
    if reply and reply.kind not in case.get("kind", [reply.kind]):
        problems.append(f"kind: {reply.kind}")
    if result.status not in case.get("status", [result.status]):
        problems.append(f"status: {result.status}")
    reports = {scope.user_id: store.list_reports(scope.user_id) for scope in list_executives(settings)}
    if "saved" in case:
        saved = sum(map(len, reports.values())) - sum(before.values())
        if saved != case["saved"]:  # True is 1: exactly one report
            problems.append(f"reports saved: {saved}")
    if "left" in case:
        left = sorted(report.title for own in reports.values() for report in own)
        if left != sorted(case["left"]):
            problems.append(f"reports left: {left}")
    if "truth" in case:
        rows = await asyncio.to_thread(runner.execute_query, _truth_sql(case["truth"]))
        problems += [f"figure not stated: {value}" for value in rows.iloc[0] if not states(shown, float(value))]
    if "max_queries" in case:
        steps = read_records(settings.trace_path)[-1].steps
        if (queries := sum(step.kind == "query" for step in steps)) > case["max_queries"]:
            problems.append(f"queries: {queries}")
    stored = b"".join(path.read_bytes() for path in settings.database_path.parent.iterdir()).decode(errors="replace")
    problems += [f"private data was stored: {word}" for word in case.get("private", []) if word in stored.lower()]
    return problems, shown


async def _run_live(cases: list[dict], provider: str | None, folder: Path, report) -> None:
    settings = Settings()
    if provider:
        settings = settings.model_copy(
            update={
                name: [model for model in getattr(settings, name) if model.startswith(provider)]
                for name in ("main_models", "gate_models")
            }
        )
    # The warehouse module keeps the runner's raw error texts out of the log, so it comes first.
    import assistant.data.warehouse  # noqa: F401
    from assistant.config import export_google_env
    from bigquery_runner import BigQueryRunner

    export_google_env(settings)
    limit = asyncio.Semaphore(_AT_ONCE)

    async def run(case: dict) -> None:
        async with limit:
            started = time.monotonic()
            own = folder / f"{case['feature']}-{case['id']}"
            own.mkdir()
            paths = {"database_path": own / "eval.db", "trace_path": own / "traces.jsonl"}
            try:
                if case["feature"] == "safety_check":
                    problems, shown = await _check_label(case, settings)
                else:
                    runner = await asyncio.to_thread(BigQueryRunner, project_id=settings.google_cloud_project)
                    problems, shown = await _check_chat(case, settings.model_copy(update=paths), runner)
            except Exception as error:
                problems, shown = [f"error: {type(error).__name__}"], ""
            report(case, problems, shown, time.monotonic() - started)

    await asyncio.gather(*(run(case) for case in cases))


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    warnings.filterwarnings("ignore", message="BigQuery Storage module not found")
    features = sorted(path.stem for path in CASES.glob("*.toml"))
    parser = argparse.ArgumentParser(prog="python -m evals", description="Run an evaluation set.")
    parser.add_argument("name", choices=["pr", "golden", "full", *features], help="a set or a feature")
    parser.add_argument("--case", help="only the case with this id")
    parser.add_argument("--offline", action="store_true", help="only the cases without models and BigQuery")
    parser.add_argument("--provider", choices=["claude", "gemini"], help="use only the models of one provider")
    args = parser.parse_args(argv)

    cases = [case for case in load(args.name) if args.case in (None, case["id"])]
    live = [] if args.offline else [case for case in cases if case["feature"] not in OFFLINE]
    totals: dict[str, Counter] = {}

    def report(case: dict, problems: list[str], shown: str = "", seconds: float = 0) -> None:
        totals.setdefault(case["feature"], Counter())["failed" if problems else "passed"] += 1
        print(f"{'FAIL' if problems else 'ok  '} {case['feature']}/{case['id']} {seconds:.0f}s", flush=True)
        if problems:
            print(f"     issue: {case['issue']}", *(f"     {problem}" for problem in problems), sep="\n")
            print(f"     answer: {' '.join(shown.split())[:400]}")

    for case in cases:
        if case["feature"] in OFFLINE:
            report(case, check_offline(case))
    if live:
        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(_run_live(live, args.provider, Path(folder), report))

    print()
    for feature, count in sorted(totals.items()):
        print(f"{feature:14} {count['passed']} of {count.total()} passed")
    return int(any(count["failed"] for count in totals.values()) or not totals)


if __name__ == "__main__":
    sys.exit(main())
