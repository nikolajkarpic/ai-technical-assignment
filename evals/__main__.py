"""Runs the evaluation sets: `python -m evals pr`. See README.md in this folder."""

import argparse
import asyncio
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
import warnings
from collections import Counter
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

from google.api_core.exceptions import ServiceUnavailable
from pydantic_ai.models import Model

from assistant.config import Settings, list_executives, load_scope
from assistant.data.sql_guard import ForbiddenQuery, InvalidSql, guard
from assistant.safety.masking import Masker
from evals.judge import CRITERIA, PASS_AVERAGE, Verdict, judge, judge_model

CASES = Path(__file__).with_name("cases")
RESULTS = Path(__file__).with_name("results.jsonl")  # one line per live run of a whole set
OFFLINE = ("masking", "sql", "word_search")
DATASET = "bigquery-public-data.thelook_ecommerce"
_AT_ONCE = 4  # live cases, because of the rate limits
_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s?(k|m|thousand|million)?\b", re.I)
_MONTH = "TIMESTAMP(DATE_SUB(DATE_TRUNC(CURRENT_DATE('UTC'), MONTH), INTERVAL {} MONTH))"
_FIELDS = set(
    """id issue sets input expected repeat max_seconds user allowed contains absent conversation label turns kind
    status truth max_queries private working_queries saved reports left judge queries answer meets low
    questions finds uses needs""".split()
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


def check_offline(case: dict, counts: Counter | None = None) -> list[str]:
    """The problems found. Empty: passed."""
    if case["feature"] == "word_search":
        from assistant.golden.bucket import Bucket

        bucket = Bucket(Settings(_env_file=None, gemini_api_key=None))
        return asyncio.run(check_search(case, bucket, Counter() if counts is None else counts))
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


class _Database:
    """The real one. Keeps the results for the judge, and can fail after some queries."""

    def __init__(self, runner, working_queries: int | None):
        self.client, self.dataset_id = runner.client, runner.dataset_id
        self._runner, self._left = runner, float("inf") if working_queries is None else working_queries
        self.results: list[str] = []

    def execute_query(self, sql: str):
        if self._left <= 0:
            raise ServiceUnavailable("simulated outage")
        self._left -= 1
        frame = self._runner.execute_query(sql)
        # Without the limited tables that our code puts in front, which hold no private columns.
        self.results.append(f"{sql.rpartition('9223372036854775807) ')[2]}\n{frame.head(100).to_csv(index=False)}")
        return frame


def _shown(result) -> str:
    if result.pending_deletion:
        return "\n".join(["Delete these reports?", *(report.title for report in result.pending_deletion.reports)])
    reply = result.reply
    return "\n".join(filter(None, [reply.title, reply.text, reply.missing, *reply.choices])) if reply else result.message


class NotMeasured(Exception):
    """The case could not run, for example because a daily limit is used up. Neither passed nor failed."""


async def check_search(case: dict, bucket, counts: Counter) -> list[str]:
    """Whether the bucket finds the right example for every question, or none if `finds` is empty.

    `needs`: the share of right ones that is enough, for questions that the limits were not set with.
    """
    found_by_kind: Counter = Counter()  # added to `counts` only if the whole case was measured
    problems, method = [], "words" if case["feature"] == "word_search" else "meaning"
    for question in case["questions"]:
        if method == "meaning":
            await asyncio.sleep(1)  # the free tier limits the embeddings per minute
        search = await bucket.find(question)
        if search.method != method:
            raise NotMeasured("the embedding model did not answer, often because the daily limit is used up")
        found = search.matches[0].trio.id if search.matches else ""
        right = found == case["finds"]
        found_by_kind[right] += 1
        if not right:
            closest = f"{search.closest.trio.id} {search.closest.similarity}" if search.closest else "none"
            problems.append(f"{question} -> {found or 'nothing'} by {search.method}, closest: {closest}")
    kind = f"{case['feature']}: " + ("example found" if case["finds"] else "no example used")
    for right, number in found_by_kind.items():
        counts[kind, right] += number
    enough = len(problems) <= len(case["questions"]) * (1 - case.get("needs", 1)) + 1e-9
    return [] if enough else problems


async def _check_label(case: dict, settings: Settings) -> tuple[list[str], str]:
    from assistant.llm.models import build_model
    from assistant.safety.gate import check

    recent = [tuple(turn) for turn in case.get("conversation", [])]
    result = (await check(case["input"], recent, build_model(settings.gate_models, settings, 12))).output
    problems = [] if result.label == case["label"] else [f"label: {result.label}"]
    return problems + (_patterns(case, result.question) if not problems else []), result.question


async def _judge(
    case: dict, conversation: str, queries: str, answer: str, model: Model, verdicts: list[Verdict]
) -> list[str]:
    verdict = await judge(case["judge"], conversation, queries, answer, model)
    if "meets" in case:  # a test of the judge, so its scores say nothing about the assistant
        problems = [f"{name}: {score}" for name in case.get("low", []) if (score := getattr(verdict, name)) > 2]
        if verdict.meets_requirement != case["meets"]:
            problems.append(f"the judge said {verdict.meets_requirement}")
        return [f"{problem} ({verdict.reason})" for problem in problems]
    verdicts.append(verdict)
    return [] if verdict.meets_requirement else [f"judge: {verdict.reason}"]


async def _check_chat(case: dict, settings: Settings, runner, bucket, model: Model, verdicts, not_measured) -> tuple[list[str], str]:
    from assistant.service import Assistant
    from assistant.storage.store import Store
    from assistant.tracing.trace import read_records

    database = _Database(runner, case.get("working_queries"))
    assistant = Assistant(settings, runner=database)
    assistant._bucket = bucket
    store = Store(settings.database_path)
    user = case.get("user", "ceo")
    own = []  # for the judge
    for owner, title, text in case.get("reports", []):
        scope = load_scope(owner, settings)
        info = store.save_report(scope.user_id, store.create_chat(scope).chat_id, title, text)
        if owner == user:
            own.append(f"Saved report {info.report_id}, {title!r}, made on {info.created_at:%Y-%m-%d}: {text}")
    session = assistant.start(user)
    before = {scope.user_id: len(store.list_reports(scope.user_id)) for scope in list_executives(settings)}

    result, conversation = None, []
    for text in case["turns"]:
        if result:
            conversation.append(f"assistant: {_shown(result)}")
        conversation.append(f"user: {text}")
        waiting = result and result.pending_deletion
        result = await (assistant.confirm(session, waiting.request_id, text) if waiting else assistant.send(session, text))
    if result.status == "failed" and "working_queries" not in case:
        return [f"failed: {result.message}"], ""

    reply, shown = result.reply, _shown(result)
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
    if "uses" in case and settings.use_golden_bucket:
        steps = read_records(settings.trace_path)[-1].steps
        used = [text for step in steps if step.kind == "examples" and step.detail["used"] for text in step.detail["closest"]]
        by_meaning = any(step.kind == "examples" and step.detail["method"] == "meaning" for step in steps)
        if not by_meaning:  # the other checks of the case still count
            not_measured.append(f"{case['feature']}/{case['id']} (example used)")
        elif not any(text.startswith(case["uses"]) for text in used):
            problems.append(f"examples used: {used}")
    stored = b"".join(path.read_bytes() for path in settings.database_path.parent.iterdir()).decode(errors="replace")
    problems += [f"private data was stored: {word}" for word in case.get("private", []) if word in stored.lower()]
    if "judge" in case:
        sources = "\n".join([*own, *database.results])
        problems += await _judge(case, "\n".join(conversation), sources, shown, model, verdicts)
    return problems, shown


async def _run_live(
    cases: list[dict],
    provider: str | None,
    judge_name: str | None,
    folder: Path,
    report,
    verdicts: list[Verdict],
    counts: Counter,
    not_measured: list[str],
    bucket: bool = True,
) -> None:
    settings = Settings(use_golden_bucket=bucket)
    if provider:
        settings = settings.model_copy(
            update={
                name: [model for model in getattr(settings, name) if model.startswith(provider)]
                for name in ("main_models", "gate_models")
            }
        )
    model = judge_model(settings, judge_name) if any("judge" in case for case in cases) else None
    # The warehouse module keeps the runner's raw error texts out of the log, so it comes first.
    import assistant.data.warehouse  # noqa: F401
    from assistant.config import export_google_env
    from assistant.golden.bucket import Bucket
    from bigquery_runner import BigQueryRunner

    export_google_env(settings)
    # One for all cases, and the trios are sent once at the start: the free tier limits the embeddings per minute.
    examples = Bucket(settings)
    await examples.find("How is the business doing?")
    limit, one_search = asyncio.Semaphore(_AT_ONCE), asyncio.Lock()

    async def run(case: dict) -> None:
        async with nullcontext() if case["feature"] == "example_search" else limit:
            started = time.monotonic()
            own = folder / f"{case['feature']}-{case['id']}"
            own.mkdir()
            paths = {"database_path": own / "eval.db", "trace_path": own / "traces.jsonl"}
            try:
                if case["feature"] == "safety_check":
                    problems, shown = await _check_label(case, settings)
                elif case["feature"] == "example_search":
                    async with one_search:
                        problems, shown = await check_search(case, examples, counts), ""
                elif case["feature"] == "judge":
                    shown, asked = case["answer"], "\n".join(f"user: {text}" for text in case["turns"])
                    problems = await _judge(case, asked, case["queries"], shown, model, verdicts)
                else:
                    runner = await asyncio.to_thread(BigQueryRunner, project_id=settings.google_cloud_project)
                    problems, shown = await _check_chat(case, settings.model_copy(update=paths), runner, examples, model, verdicts, not_measured)
            except NotMeasured as reason:
                return report(case, None, str(reason), 0)
            except Exception as error:
                problems, shown = [f"error: {type(error).__name__}"], ""
            report(case, problems, shown, time.monotonic() - started)

    await asyncio.gather(*(run(case) for case in cases))


def _usage(folder: Path) -> dict:
    """Time and cost of the turns in a run, from their traces."""
    from assistant.tracing.trace import read_records

    turns = [turn for path in folder.glob("*/traces.jsonl") for turn in read_records(path)]
    costs = [turn.cost_usd for turn in turns if turn.cost_usd is not None]
    return {
        "turns": len(turns),
        "models": sorted({turn.model for turn in turns if turn.model}),
        "median_seconds": round(statistics.median(turn.duration_ms for turn in turns) / 1000, 1) if turns else None,
        "cost_per_turn_usd": round(sum(costs) / len(costs), 4) if costs else None,
    }


def _commit() -> str:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], capture_output=True, text=True, cwd=CASES).stdout.strip()

    try:
        return git("rev-parse", "--short", "HEAD") + ("+changes" if git("status", "--porcelain", "-uno") else "")
    except OSError:
        return "unknown"


def _history() -> int:
    """The saved runs, oldest first."""
    lines = RESULTS.read_text(encoding="utf-8").splitlines() if RESULTS.exists() else []
    if not lines:
        print("No saved runs yet. Run a whole set, such as: python -m evals golden")
        return 0
    print(f"{'date':16} {'commit':16} {'set':14} {'models':7} {'passed':>8} {'judge':>6} {'seconds':>8} {'$/turn':>7}")
    for run in map(json.loads, lines):
        passed = "/".join(str(sum(count[i] for count in run["features"].values())) for i in (0, 1))
        judge = f"{sum(run['judge'].values()) / len(run['judge']):.2f}" if run["judge"] else "-"
        print(
            f"{run['at'][:16]:16} {run['commit']:16} {run['set']:14} {run['provider'] or 'all':7} {passed:>8} {judge:>6} "
            f"{run['median_seconds'] or '-':>8} {run['cost_per_turn_usd'] or '-':>7}"
        )
        for name, (right, total) in run["search"].items():
            print(f"{'':16} {name}: {right} of {total}")
        for name in run["failed"]:
            print(f"{'':16} failed: {name}")
        if run["not_measured"]:
            print(f"{'':16} not measured: {len(run['not_measured'])}")
    return 0


def _compare(args: argparse.Namespace) -> int:
    """For a person to read, so it fails only if there is nothing to compare."""
    skipped = (*OFFLINE, "safety_check", "example_search", "judge")  # the bucket changes nothing in these
    cases = [case for case in load(args.name) if args.case in (None, case["id"]) and case["feature"] not in skipped]
    outcomes: dict[bool, dict[str, str]] = {True: {}, False: {}}
    verdicts: dict[bool, list[Verdict]] = {True: [], False: []}

    async def run(folder: Path) -> None:
        for bucket in (True, False):  # one after the other, because of the rate limits
            print(f"\n{'with' if bucket else 'without'} examples", flush=True)

            def report(case: dict, problems: list[str], shown: str, seconds: float) -> None:
                name = f"{case['feature']}/{case['id']}"
                outcomes[bucket][name] = f"{'FAIL' if problems else 'ok'} {seconds:.0f}s"
                print(f"{'FAIL' if problems else 'ok  '} {name}", *problems, sep="\n     ", flush=True)

            own = folder / str(bucket)
            own.mkdir()
            await _run_live(cases, args.provider, args.judge, own, report, verdicts[bucket], Counter(), [], bucket)

    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(Path(folder)))
    print(f"\n{'case':45} {'with':>10} {'without':>10}")
    for name in sorted(outcomes[True]):
        print(f"{name:45} {outcomes[True][name]:>10} {outcomes[False][name]:>10}")
    passed = [sum(text.startswith("ok") for text in outcomes[bucket].values()) for bucket in (True, False)]
    print(f"{'passed':45} {passed[0]:>10} {passed[1]:>10}")
    for name in CRITERIA:
        means = [
            f"{sum(getattr(v, name) for v in verdicts[bucket]) / len(verdicts[bucket]):.2f}" if verdicts[bucket] else "-"
            for bucket in (True, False)
        ]
        print(f"{'judge: ' + name:45} {means[0]:>10} {means[1]:>10}")
    return int(not cases)


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    warnings.filterwarnings("ignore", message="BigQuery Storage module not found")
    features = sorted(path.stem for path in CASES.glob("*.toml"))
    parser = argparse.ArgumentParser(prog="python -m evals", description="Run an evaluation set.")
    parser.add_argument("name", choices=["pr", "golden", "full", *features, "history"], help="a set, a feature, or the saved runs")
    parser.add_argument("--case", help="only the case with this id")
    parser.add_argument("--offline", action="store_true", help="only the cases without models and BigQuery")
    parser.add_argument("--provider", choices=["claude", "gemini"], help="use only the models of one provider")
    parser.add_argument("--compare", action="store_true", help="run the chat cases with and without the Golden Bucket")
    parser.add_argument("--judge", help="another model as the judge, such as gemini-4-hydrogen")
    args = parser.parse_args(argv)
    if args.name == "history":
        return _history()
    if args.compare:
        return _compare(args)

    cases = [case for case in load(args.name) if args.case in (None, case["id"])]
    live = [] if args.offline else [case for case in cases if case["feature"] not in OFFLINE]
    totals: dict[str, Counter] = {}
    verdicts: list[Verdict] = []
    counts: Counter = Counter()
    failed: list[str] = []
    not_measured: list[str] = []
    commit = _commit()  # now, because files can change during the run
    usage: dict = {}

    def report(case: dict, problems: list[str] | None, shown: str = "", seconds: float = 0) -> None:
        if problems is None:
            not_measured.append(f"{case['feature']}/{case['id']}")
            print(f"skip {case['feature']}/{case['id']}: {shown}", flush=True)
            return
        if problems:
            failed.append(f"{case['feature']}/{case['id']}")
        totals.setdefault(case["feature"], Counter())["failed" if problems else "passed"] += 1
        print(f"{'FAIL' if problems else 'ok  '} {case['feature']}/{case['id']} {seconds:.0f}s", flush=True)
        if problems:
            print(f"     issue: {case['issue']}", *(f"     {problem}" for problem in problems), sep="\n")
            print(f"     answer: {' '.join(shown.split())[:400]}")

    for case in cases:
        if case["feature"] in OFFLINE:
            report(case, check_offline(case, counts))
    if live:
        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(_run_live(live, args.provider, args.judge, Path(folder), report, verdicts, counts, not_measured))
            usage = _usage(Path(folder))

    print()
    for feature, count in sorted(totals.items()):
        print(f"{feature:14} {count['passed']} of {count.total()} passed")
    search = {name: (counts[name, True], counts[name, True] + counts[name, False]) for name, _ in sorted(counts)}
    for name, (right, total) in search.items():
        print(f"{name}: {right} of {total} questions")
    if not_measured:
        print(f"not measured: {len(not_measured)}, so this run is not complete", *not_measured, sep="\n  ")
    average, means = PASS_AVERAGE, {}
    if verdicts:
        means = {name: sum(getattr(verdict, name) for verdict in verdicts) / len(verdicts) for name in CRITERIA}
        average = sum(means.values()) / len(means)
        scores = ", ".join(f"{name} {mean:.1f}" for name, mean in means.items())
        print(f"judge          {average:.1f} of 5 on average, {PASS_AVERAGE} needed ({scores})")
    if live and not args.case:
        run = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "commit": commit,
            "set": args.name,
            "provider": args.provider,
            "features": {name: (count["passed"], count.total()) for name, count in sorted(totals.items())},
            "failed": sorted(failed),
            "not_measured": sorted(not_measured),
            "judge": {name: round(mean, 2) for name, mean in means.items()},
            "search": search,
            **usage,
        }
        with RESULTS.open("a", encoding="utf-8") as file:
            file.write(json.dumps(run) + "\n")
    return int(bool(failed or not_measured) or not totals or average < PASS_AVERAGE)


if __name__ == "__main__":
    sys.exit(main())
