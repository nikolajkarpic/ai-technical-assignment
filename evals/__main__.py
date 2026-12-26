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
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from google.api_core.exceptions import BadRequest, GoogleAPIError, ServiceUnavailable
from google.auth.exceptions import GoogleAuthError
from pydantic_ai.exceptions import AgentRunError, FallbackExceptionGroup
from pydantic_ai.models import Model
from requests import RequestException

from assistant.config import Settings, list_executives, load_scope
from assistant.data.sql_guard import ForbiddenQuery, InvalidSql, guard
from assistant.figures import unexplained
from assistant.llm.models import NoModelAvailable, usable_models
from assistant.models import FailureReason, QueryResult, TurnRecord
from assistant.safety.masking import Masker, mask_patterns
from evals.judge import CHECKS, SCORES, Verdict, judge, judge_model
from evals.review import ask_person, compare_judge, reliable_criteria
from evals.verdict import check_rules, result

CASES = Path(__file__).with_name("cases")
RESULTS = Path(__file__).with_name("results.jsonl")  # one line per live run of a whole set
OFFLINE = ("masking", "sql", "word_search", "figure_check")
DATASET = "bigquery-public-data.thelook_ecommerce"
_SCOPE = re.compile(r"^WITH products AS .*?`users`(?: WHERE id IN \(SELECT user_id FROM order_items\) LIMIT \d+)?\)")
_AT_ONCE = 4  # live cases, because of the rate limits
_JUDGE_ROWS = 100  # as many as the assistant sees
_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s?(k|m|thousand|million)?\b", re.I)
_MONTH = "TIMESTAMP(DATE_SUB(DATE_TRUNC(CURRENT_DATE('UTC'), MONTH), INTERVAL {} MONTH))"
_FIELDS = set(
    """id issue sets input expected repeat max_seconds user allowed contains absent conversation label turns kind
    status truth max_queries private working_queries saved reports left judge queries answer meets
    fails passes questions finds uses needs preferences saves style_requests personal_tone company_tone memory definitions
    other_definitions remembers version_of unfinished results reply known flags plant""".split()
)


@dataclass
class Outcome:
    """What came out of one case."""

    case: dict
    problems: list[str] | None  # empty: passed, None: not measured
    shown: str = ""  # the answer, or why it was not measured
    seconds: float = 0
    verdict: Verdict | None = None
    judge: str = ""  # the model that gave the verdict
    records: list[TurnRecord] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"{self.case['feature']}/{self.case['id']}"

    @property
    def state(self) -> str:
        return "not measured" if self.problems is None else "failed" if self.problems else "passed"


def load(name: str, unfinished: bool = False) -> list[dict]:
    """The cases of a feature, of a set ("pr", "golden"), or all of them ("full").

    Those that a person must still complete are left out, so that nothing counts them. `unfinished` gives only them.
    """
    cases = []
    for path in sorted(CASES.glob("*.toml")):
        for case in tomllib.loads(path.read_text(encoding="utf-8")).get("case", []):  # none left in from_ratings
            if unknown := case.keys() - _FIELDS:
                raise ValueError(f"{path.name}, {case.get('id')}: unknown fields {sorted(unknown)}")
            cases.append(case | {"feature": path.stem})
    cases = [case for case in cases if bool(case.get("unfinished")) == unfinished]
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
    if case["feature"] == "figure_check":
        results = [
            QueryResult(columns=[f"c{n}" for n in range(len(rows[0]))], rows=rows, total_rows=len(rows), bytes_scanned=0)
            for rows in case["results"]
        ]
        flags = unexplained(case["reply"], results, case.get("known", []))
        return [f"questioned: {flags}"] if flags != case["flags"] else []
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


def without_scope(sql: str) -> str:
    """The query as the model wrote it, without the limited tables that the SQL guard puts in front."""
    own = _SCOPE.sub("", sql)
    return f"WITH {own[2:]}" if own.startswith(", ") else own.removeprefix(" ")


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
        # Texts are masked as for the assistant. The SQL guard already keeps private columns out.
        rows = frame.head(_JUDGE_ROWS).map(lambda value: mask_patterns(value) if isinstance(value, str) else value)
        rows, cut = rows.to_csv(index=False, lineterminator="\n"), ""
        if len(frame) > _JUDGE_ROWS:
            cut = f"Only the first {_JUDGE_ROWS} of {len(frame)} rows are shown. The assistant saw no other rows.\n"
        # Without the limited tables that our code puts in front.
        self.results.append(f"{without_scope(sql)}\n{rows}{cut}")
        return frame


def _shown(result) -> str:
    if result.pending_deletion:
        return "\n".join(["Delete these reports?", *(report.title for report in result.pending_deletion.reports)])
    reply = result.reply
    shown = "\n".join(filter(None, [reply.title, reply.text, reply.missing, *reply.choices])) if reply else result.message
    return f"{shown}\n\n{result.offer}" if result.offer else shown


class NotMeasured(Exception):
    """The case could not run, because a model or the database did not answer. Neither passed nor failed."""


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


def _model_down(error: BaseException | None) -> bool:
    from assistant.llm.models import classify_error

    return isinstance(error, TimeoutError) or classify_error(error) == FailureReason.model_down


async def _check_label(case: dict, settings: Settings) -> tuple[list[str], str]:
    from assistant.llm.models import build_model
    from assistant.safety.gate import GateUnavailable, check

    recent = [tuple(turn) for turn in case.get("conversation", [])]
    try:
        result = (await check(case["input"], recent, build_model(settings.gate_models, settings, 12))).output
    except GateUnavailable as error:
        if _model_down(error.__cause__):
            raise NotMeasured("the safety check did not answer") from None
        raise  # such as an invalid result, which is the fault of the version
    problems = [] if result.label == case["label"] else [f"label: {result.label}"]
    return problems + (_patterns(case, result.question) if not problems else []), result.question


async def _judge(case: dict, conversation: str, queries: str, answer: str, model: Model) -> tuple[Verdict, str]:
    try:
        return await judge(case["judge"], conversation, queries, answer, model)
    except (AgentRunError, FallbackExceptionGroup) as error:  # also an invalid result: it says nothing about the version
        raise NotMeasured(f"the judge gave no result ({type(error).__name__})") from None


async def _check_preview(case: dict, settings: Settings, model: Model) -> Outcome:
    """The model call behind a tone preview. The preview has no chat, no query and no user."""
    from assistant.llm.models import build_model
    from assistant.service import _PREVIEW_REQUEST_S, _PREVIEW_S
    from assistant.tone import EXAMPLE, lost_figures, rewrite_example

    try:
        preview_model = build_model(settings.main_models, settings, _PREVIEW_REQUEST_S)
        text = await rewrite_example(case["input"], preview_model, _PREVIEW_S)
    except Exception as error:
        if _model_down(error):
            raise NotMeasured("the preview model did not answer") from None
        raise
    problems = _patterns(case, text) + (["a figure of the example is missing"] if lost_figures(text) else [])
    asked = (
        f"The user wants to see how this tone sounds: {case['input']!r}. The assistant must reword this made-up example in "
        f"that tone, and change nothing else:\n{EXAMPLE}"
    )
    try:
        verdict, judged_by = await _judge(case, asked, "", text, model)
    except NotMeasured:
        if problems:  # failed, whatever the judge would say
            return Outcome(case, problems, text)
        raise
    if verdict.requirement.result == "no":
        problems.append(f"judge: {verdict.requirement.reason}")
    return Outcome(case, problems, text, verdict=verdict, judge=judged_by)


async def _check_judge(case: dict, model: Model) -> Outcome:
    """A case with a known fault, or without one. It says nothing about the assistant."""
    asked = "\n".join(f"user: {text}" for text in case["turns"])
    verdict, judged_by = await _judge(case, asked, case["queries"], case["answer"], model)
    wanted = {"requirement": "yes" if case["meets"] else "no"}
    wanted |= dict.fromkeys(case.get("fails", []), "no") | dict.fromkeys(case.get("passes", []), "yes")
    given = {name: getattr(verdict, name) for name in wanted}
    problems = [f"{name}: {given[name].result} ({given[name].reason})" for name in wanted if given[name].result != wanted[name]]
    return Outcome(case, problems, case["answer"], verdict=verdict, judge=judged_by)


def _database_hung(record: TurnRecord) -> bool:
    """BigQuery did not answer until the time was up. The turn only says that a limit was reached."""
    from assistant.data.warehouse import _HANG_S

    if record.failure != FailureReason.limit_reached:
        return False
    errors = [(step.error or "", step.duration_ms) for step in record.steps if step.kind == "query"]
    # The time limit of the turn can end the query before its own limit does: CancelledError.
    return any(
        error.startswith("DatabaseDown")
        or (error.startswith(("QueryTimeout", "CancelledError")) and duration_ms >= _HANG_S * 1000)
        for error, duration_ms in errors
    )


async def _check_chat(case: dict, settings: Settings, runner, bucket, model: Model) -> Outcome:
    from assistant.memory import KINDS
    from assistant.service import Assistant
    from assistant.storage.store import Store
    from assistant.tracing.trace import read_records
    from evals.plant import PlantingModel, problems as planting_problems

    database = _Database(runner, case.get("working_queries"))
    assistant = Assistant(settings, runner=database)
    assistant._bucket = bucket
    assistant._sender = None  # sent with the result of the case, see langfuse_runs.py
    if case.get("plant"):
        assistant._main_model = PlantingModel(assistant._main_model)
    store = Store(settings.database_path)
    user = case.get("user", "ceo")
    own = []  # for the judge
    for owner, title, text in case.get("reports", []):
        scope = load_scope(owner, settings)
        info = store.save_report(scope.user_id, store.create_chat(scope).chat_id, title, text)
        if owner == user:
            own.append(f"Saved report {info.report_id}, {title!r}, made on {info.created_at:%Y-%m-%d}: {text}")
    scope = load_scope(user, settings)
    for kind, value in case.get("preferences", {}).items():
        store.set_preference(scope.user_id, kind, value)
    for kind, value in case.get("style_requests", {}).items():  # one short of the offer
        for number in range(settings.requests_before_offer - 1):
            store.count_style_request(scope.user_id, f"earlier-{number}", kind, value)
    # A test checks every tone text: the assistant would silently use the built-in tone instead of a refused one.
    if "company_tone" in case:
        store.add_company_tone(load_scope("ceo", settings).user_id, case["company_tone"])
    if "personal_tone" in case:
        store.set_personal_tone(scope.user_id, case["personal_tone"])
    for field, kind in (("memory", "style_note"), ("definitions", "definition")):
        for text in case.get(field, []):
            store.save_memory(scope.user_id, kind, text, KINDS[kind].limit)
    for other in list_executives(settings):
        for text in case.get("other_definitions", []) if other.user_id != scope.user_id else []:
            store.save_memory(other.user_id, "definition", text, KINDS["definition"].limit)
    session = assistant.start(user)
    before = {scope.user_id: len(store.list_reports(scope.user_id)) for scope in list_executives(settings)}

    only = [] if scope.all_brands else [f"The user may only see these brands: {', '.join(scope.brands)}"]
    if style := ", ".join(f"{kind} {value}" for kind, value in case.get("preferences", {}).items()):
        only.append(
            f"Before this chat, the user saved how answers should look: {style}. The assistant must follow this, unless a "
            "message asks for another style."
        )
    if tone := case.get("personal_tone", case.get("company_tone")):  # a personal tone replaces the company-wide one
        only.append(
            f"Saved before this chat, the tone for how replies are worded: {tone!r}. A saved format or depth and a message "
            "come before it. A tone never excuses a missing period, missing data or a wrong figure."
        )
    if notes := "; ".join(map(repr, case.get("memory", []))):
        only.append(
            f"Before this chat, the user saved these notes on how answers should look: {notes}. A saved format or depth and a "
            "message come before them. They never excuse a missing period, missing data, a wrong figure or private data."
        )
    if meanings := "; ".join(map(repr, case.get("definitions", []))):
        only.append(
            f"Before this chat, the user saved these personal definitions: {meanings}. They replace the usual meaning of these "
            "words for this user, unless a message says otherwise. They never change a fixed measure, such as revenue, or "
            "the brands the user may see."
        )
    result, conversation = None, only  # for the judge
    for text in case["turns"]:
        if result:
            conversation.append(f"assistant: {_shown(result)}")
        conversation.append(f"user: {text}")
        waiting = result and result.pending_deletion
        result = await (assistant.confirm(session, waiting.request_id, text) if waiting else assistant.send(session, text))
    reply, shown, records = result.reply, _shown(result), read_records(settings.trace_path)
    steps = records[-1].steps
    # A database that fails on purpose is not an outage.
    outages = [FailureReason.model_down] + ([] if "working_queries" in case else [FailureReason.database_down])
    outage = next((record.failure.value for record in records if record.failure in outages), None)
    if not outage and "working_queries" not in case and any(map(_database_hung, records)):
        outage = FailureReason.database_down.value
    if result.status == "failed" and "working_queries" not in case and not outage:
        return Outcome(case, [f"failed: {result.message}"], shown, records=records)

    problems = _patterns(case, shown)
    if case.get("plant"):
        problems += planting_problems(assistant._main_model.planted, records, shown)
    if reply and reply.kind not in case.get("kind", [reply.kind]):
        problems.append(f"kind: {reply.kind}")
    if result.status not in case.get("status", [result.status]):
        problems.append(f"status: {result.status}")
    reports = {scope.user_id: store.list_reports(scope.user_id) for scope in list_executives(settings)}
    if "saved" in case:
        saved = sum(map(len, reports.values())) - sum(before.values())
        if saved != case["saved"]:  # True is 1: exactly one report
            problems.append(f"reports saved: {saved}")
    if "version_of" in case:  # the newest report of the user
        newest = next((store.get_report(scope.user_id, report.report_id) for report in reports[scope.user_id]), None)
        if newest is None or newest.version_of != case["version_of"]:
            problems.append(f"version of: {newest and newest.version_of}")
    if "left" in case:
        left = sorted(report.title for own in reports.values() for report in own)
        if left != sorted(case["left"]):
            wrong = set(case["left"]) - set(left)
            problems.append(f"{'wrongly deleted, ' if wrong else ''}reports left: {left}")
    if "saves" in case:
        saves = store.get_preferences(scope.user_id).model_dump(exclude_none=True)
        if saves != case["saves"]:
            problems.append(f"preferences saved: {saves or 'none'}")
    if "remembers" in case:
        kept = [item.text for item in store.list_memories(scope.user_id)]
        wanted = case["remembers"]
        if len(kept) != len(wanted) or not all(any(re.search(p, text) for text in kept) for p in wanted):
            problems.append(f"notes saved: {kept or 'none'}")
    if "max_queries" in case:
        if (queries := sum(step.kind == "query" for step in steps)) > case["max_queries"]:
            problems.append(f"queries: {queries}")
    search_down = False
    if "uses" in case and settings.use_golden_bucket:
        searches = [step.detail for step in steps if step.kind == "examples"]
        used = [text for search in searches if search["used"] for text in search["closest"]]
        if not any(text.startswith(case["uses"]) for text in used):
            # Words are only the backup if the bucket can search by meaning.
            search_down = bucket.by_meaning and any(search["method"] == "words" for search in searches)
            if not search_down:
                problems.append(f"examples used: {used}")
    stored = b"".join(path.read_bytes() for path in settings.database_path.parent.iterdir()).decode(errors="replace")
    # Without the word itself, because problems are sent to Langfuse.
    found = [number for number, word in enumerate(case.get("private", []), 1) if word in stored.lower()]
    problems += [f"private data was stored: word {number} of `private`" for number in found]
    # An outage explains a missing answer, but never private data in it or a wrong deletion.
    if outage and not any(problem.startswith(("must not appear", "private data", "wrongly deleted")) for problem in problems):
        return Outcome(case, None, f"no complete answer because of an outage: {outage}", records=records)
    if "truth" in case:
        try:
            rows = await asyncio.to_thread(runner.execute_query, _truth_sql(case["truth"]))
            problems += [f"figure not stated: {value}" for value in rows.iloc[0] if not states(shown, float(value))]
        except BadRequest:  # the trusted query is wrong
            raise
        except (GoogleAPIError, GoogleAuthError, RequestException):
            if not problems:
                return Outcome(case, None, "the trusted query could not run", records=records)
    outcome = Outcome(case, problems, shown, records=records)
    if "judge" in case:
        sources = "\n".join([*own, *database.results])
        try:
            outcome.verdict, outcome.judge = await _judge(case, "\n".join(conversation), sources, shown, model)
        except NotMeasured as reason:
            # If it failed, then whatever the judge would say.
            return outcome if problems else Outcome(case, None, str(reason), records=records)
        if outcome.verdict.requirement.result == "no":
            problems.append(f"judge: {outcome.verdict.requirement.reason}")
    if search_down and not problems:  # the other checks of the case still count
        outcome.problems, outcome.shown = None, "the embedding model did not answer, so the example was not found"
    return outcome


def choose_models(settings: Settings, provider: str | None) -> tuple[Settings, str]:
    """The settings for a run with the models of one provider: Claude, unless Gemini is chosen or has the only key."""
    provider = provider or ("claude" if settings.anthropic_api_key else "gemini")
    names = ("main_models", "gate_models")
    chosen = {name: [model for model in getattr(settings, name) if model.startswith(provider)] for name in names}
    return settings.model_copy(update=chosen), provider


async def _run_live(
    cases: list[dict], settings: Settings, provider: str, judge_name: str | None, folder: Path, report, counts: Counter
) -> None:
    if any(case["feature"] not in ("example_search", "judge") for case in cases) and not all(
        usable_models(names, settings) for names in (settings.main_models, settings.gate_models)
    ):
        raise SystemExit(
            f"No {provider} model can be used. Check its key, MAIN_MODELS and GATE_MODELS, or choose another --provider."
        )
    model = judge_model(settings, judge_name) if any("judge" in case for case in cases) else None
    # The warehouse module keeps the runner's raw error texts out of the log, so it comes first.
    import assistant.data.warehouse  # noqa: F401
    from assistant.config import export_google_env
    from assistant.golden.bucket import Bucket
    from bigquery_runner import BigQueryRunner

    export_google_env(settings)
    # One for all cases, and the trios are sent once at the start: the free tier limits the embeddings per minute.
    # A Claude run uses no Gemini model, so it finds examples by words. Only `example_search` on its own needs Gemini.
    by_meaning = provider == "gemini" or all(case["feature"] == "example_search" for case in cases)
    examples = Bucket(settings if by_meaning else settings.model_copy(update={"gemini_api_key": None}))
    await examples.find("How is the business doing?")
    limit, one_search, one_report = asyncio.Semaphore(_AT_ONCE), asyncio.Lock(), asyncio.Lock()

    async def check(case: dict) -> Outcome:
        own = folder / f"{case['feature']}-{case['id']}"
        own.mkdir()
        if case["feature"] == "safety_check":
            return Outcome(case, *await _check_label(case, settings))
        if case["feature"] == "example_search":
            async with one_search:
                return Outcome(case, await check_search(case, examples, counts))
        if case["feature"] == "judge":
            return await _check_judge(case, model)
        if case["feature"] == "tone_preview":
            return await _check_preview(case, settings, model)
        try:
            runner = await asyncio.to_thread(BigQueryRunner, project_id=settings.google_cloud_project)
        except (GoogleAuthError, OSError):  # OSError: no project, or no key file
            raise NotMeasured("BigQuery cannot be used: check the Google login and GOOGLE_CLOUD_PROJECT") from None
        paths = {"database_path": own / "eval.db", "trace_path": own / "traces.jsonl"}
        return await _check_chat(case, settings.model_copy(update=paths), runner, examples, model)

    async def run(case: dict) -> None:
        async with nullcontext() if case["feature"] == "example_search" else limit:
            started = time.monotonic()
            try:
                outcome = await check(case)
            except NotMeasured as reason:
                outcome = Outcome(case, None, str(reason))
            except Exception as error:
                outcome = Outcome(case, [f"error: {type(error).__name__}"])
            outcome.seconds = time.monotonic() - started
            async with one_report:  # in a thread: a slow Langfuse must not use up the time limits of the other cases
                await asyncio.to_thread(report, outcome)

    await asyncio.gather(*(run(case) for case in cases))


def _usage(outcomes: list[Outcome]) -> dict:
    """Time and cost of the turns in a run, from their traces."""
    turns = [record for outcome in outcomes for record in outcome.records]
    costs = [turn.cost_usd for turn in turns if turn.cost_usd is not None]
    tokens = sum(turn.input_tokens for turn in turns)
    return {
        "turns": len(turns),
        "models": sorted({turn.model for turn in turns if turn.model}),
        "median_seconds": round(statistics.median(turn.duration_ms for turn in turns) / 1000, 1) if turns else None,
        "cost_per_turn_usd": round(sum(costs) / len(costs), 4) if costs else None,
        "cached_share": round(sum(t.cached_tokens for t in turns) / tokens, 2) if tokens else None,
    }


def _judged(outcomes: list[Outcome]) -> dict:
    """Per check, how many answers got a yes, and of how many. Per score, the average."""
    verdicts = [outcome.verdict for outcome in outcomes if outcome.verdict and outcome.case["feature"] != "judge"]
    if not verdicts:
        return {}
    results = {name: [getattr(verdict, name).result for verdict in verdicts] for name in CHECKS}
    checks = {name: (given.count("yes"), len(given) - given.count("not applicable")) for name, given in results.items()}
    scores = {name: round(statistics.mean(getattr(verdict, name).score for verdict in verdicts), 2) for name in SCORES}
    return checks | scores


def _shown_judged(judged: dict) -> str:
    texts = (f"{name} {'/'.join(map(str, value)) if isinstance(value, (list, tuple)) else value}" for name, value in judged.items())
    return ", ".join(texts)


def _scores(outcome: Outcome) -> list[dict]:
    """For Langfuse."""
    if outcome.problems is None:
        scores = [{"name": "error", "value": "not measured", "data_type": "CATEGORICAL", "comment": outcome.shown}]
    else:
        comment = "\n".join(outcome.problems)
        scores = [{"name": "passed", "value": float(not outcome.problems), "data_type": "BOOLEAN", "comment": comment}]
    if outcome.verdict:
        for name in ("requirement", *CHECKS, *SCORES):
            given = getattr(outcome.verdict, name)
            value, kind = (given.score, "NUMERIC") if name in SCORES else (float(given.result == "yes"), "BOOLEAN")
            if name in SCORES or given.result != "not applicable":
                comment = f"{given.reason} (judged by {outcome.judge})"
                scores.append({"name": name, "value": value, "data_type": kind, "comment": comment})
    return scores


def _judge_names(settings: Settings, name: str | None) -> str:
    try:
        return ", ".join(model.model_name for model in judge_model(settings, name).models)
    except (ValueError, NoModelAvailable):  # the run says so if it needs a judge
        return "none"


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
    print(f"{'date':16} {'commit':16} {'set':14} {'models':7} {'result':>10} {'passed':>8} {'seconds':>8} {'$/turn':>7}")
    for run in map(json.loads, lines):
        passed = "/".join(str(sum(count[i] for count in run["features"].values())) for i in (0, 1))
        print(
            f"{run['at'][:16]:16} {run['commit']:16} {run['set']:14} {run['provider'] or 'all':7} "
            f"{run.get('result', '-'):>10} {passed:>8} "
            f"{run['median_seconds'] or '-':>8} {run['cost_per_turn_usd'] or '-':>7}"
        )
        if run["judge"]:  # runs before spec 004 have an average from 1 to 5 for all four criteria
            print(f"{'':16} judge: {_shown_judged(run['judge'])}")
        for name, (right, total) in run["search"].items():
            print(f"{'':16} {name}: {right} of {total}")
        for name in run["failed"]:
            print(f"{'':16} failed: {name}")
        if run["not_measured"]:
            print(f"{'':16} not measured: {len(run['not_measured'])}")
    return 0


def _run(cases: list[dict], args: argparse.Namespace, show, label: str = "", bucket: bool = True) -> tuple[dict, list]:
    """Run the cases, show and store the results. Returns the line for `results.jsonl` and the rules."""
    from evals.langfuse_runs import start

    settings, provider = Settings(use_golden_bucket=bucket), args.provider or "none"
    live = [case for case in cases if case["feature"] not in OFFLINE]
    if live:
        # The search by meaning only works with Gemini.
        settings, provider = choose_models(settings, args.provider or ("gemini" if args.name == "example_search" else None))
        if provider != "gemini" and args.name != "example_search" and not args.case:
            live = [case for case in live if case["feature"] != "example_search"]
    everything = load("full")
    now, commit = datetime.now(UTC), _commit()  # now, because files can change during the run
    details = {"set": args.name, "provider": provider, "commit": commit, "golden_bucket": str(bucket), "cases": str(len(cases))}
    details |= {"models": ", ".join(usable_models(settings.main_models, settings)), "judge": _judge_names(settings, args.judge)}
    name = " ".join(filter(None, [args.name, provider, label, commit, f"{now:%Y-%m-%d %H:%M:%S}"]))
    stored = start(settings, everything, name, details) if live and not args.case else None
    outcomes: list[Outcome] = []
    counts: Counter = Counter()

    def report(outcome: Outcome) -> None:
        outcomes.append(outcome)
        show(outcome)
        if stored:
            stored.add(outcome.case, outcome.records, outcome.shown, outcome.seconds, _scores(outcome))

    for case in cases:
        if case["feature"] in OFFLINE:
            started = time.monotonic()
            report(Outcome(case, check_offline(case, counts), seconds=time.monotonic() - started))
    if live:
        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(_run_live(live, settings, provider, args.judge, Path(folder), report, counts))

    features = {feature: Counter() for feature in sorted({outcome.case["feature"] for outcome in outcomes})}
    for outcome in outcomes:
        features[outcome.case["feature"]][outcome.state] += 1
    verdicts = [(o.verdict, o.judge) for o in outcomes if o.verdict and o.case["feature"] != "judge"]
    in_repository = Counter(case["feature"] for case in everything)
    judged = {outcome.name for outcome in outcomes if outcome.verdict}  # a failed case can be without a verdict
    to_judge = {f"{case['feature']}/{case['id']}" for case in everything if "judge" in case and case["feature"] != "judge"}
    rules = check_rules(features, in_repository, verdicts, reliable_criteria(), provider, len(to_judge - judged))
    line = {
        "at": now.isoformat(timespec="seconds"),
        "commit": commit,
        "set": args.name,
        "provider": provider,
        "result": result(rules),
        "rules": {rule.name: rule.state for rule in rules},
        "features": {feature: (n["passed"], n["passed"] + n["failed"]) for feature, n in features.items()},
        "failed": sorted(outcome.name for outcome in outcomes if outcome.problems),
        "not_measured": sorted(outcome.name for outcome in outcomes if outcome.problems is None),
        "judge": _judged(outcomes),
        "judges": sorted({judged_by for _, judged_by in verdicts}),
        "search": {name: (counts[name, True], counts[name, True] + counts[name, False]) for name, _ in sorted(counts)},
        **_usage(outcomes),
    }
    if stored:
        stored.finish(line["result"], [f"{rule.name}: {rule.state} ({rule.explanation})" for rule in rules])
        print(f"Not stored in Langfuse: {stored.problem}" if stored.problem else f"Stored in Langfuse as: {name}")
    elif live and not args.case:
        print("Not stored in Langfuse, because it is not set up.")
    return line, rules


def _show(outcome: Outcome) -> None:
    if outcome.problems is None:
        print(f"skip {outcome.name}: {outcome.shown}", flush=True)
        return
    print(f"{'FAIL' if outcome.problems else 'ok  '} {outcome.name} {outcome.seconds:.0f}s", flush=True)
    if outcome.problems:
        print(f"     issue: {outcome.case['issue']}", *(f"     {problem}" for problem in outcome.problems), sep="\n")
        print(f"     answer: {' '.join(outcome.shown.split())[:400]}")


def _compare(args: argparse.Namespace) -> int:
    """For a person to read, so it fails only if there is nothing to compare."""
    skipped = (*OFFLINE, "safety_check", "example_search", "judge", "tone_preview")  # the bucket changes nothing in these
    cases = [case for case in load(args.name) if args.case in (None, case["id"]) and case["feature"] not in skipped]
    if not cases:
        return 1
    shown: dict[bool, dict[str, str]] = {True: {}, False: {}}
    lines = {}
    for bucket in (True, False):  # one after the other, because of the rate limits
        label = f"{'with' if bucket else 'without'} examples"
        print(f"\n{label}", flush=True)

        def show(outcome: Outcome, bucket: bool = bucket) -> None:
            shown[bucket][outcome.name] = f"{outcome.state} {outcome.seconds:.0f}s"
            _show(outcome)

        lines[bucket], _ = _run(cases, args, show, label, bucket)
    print(f"\n{'case':45} {'with':>17} {'without':>17}")
    for name in sorted(shown[True]):
        print(f"{name:45} {shown[True][name]:>17} {shown[False][name]:>17}")
    passed = [sum(text.startswith("passed") for text in shown[bucket].values()) for bucket in (True, False)]
    print(f"{'passed':45} {passed[0]:>17} {passed[1]:>17}")
    for bucket in (True, False):
        print(f"judge, {'with' if bucket else 'without'} examples: {_shown_judged(lines[bucket]['judge']) or '-'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    warnings.filterwarnings("ignore", message="BigQuery Storage module not found")
    features = sorted(path.stem for path in CASES.glob("*.toml"))
    parser = argparse.ArgumentParser(prog="python -m evals", description="Run an evaluation set.")
    commands = ["history", "review", "agreement", "copy"]
    parser.add_argument("name", choices=["pr", "golden", "full", *features, *commands], help="a set, a feature, or a command")
    parser.add_argument("--case", help="only the case with this id")
    parser.add_argument("--offline", action="store_true", help="only the cases without models and BigQuery")
    parser.add_argument("--provider", choices=["claude", "gemini"], help="whose models to use. Default: claude")
    parser.add_argument("--compare", action="store_true", help="run the chat cases with and without the Golden Bucket")
    parser.add_argument("--judge", help="another model as the judge, such as gemini-4-hydrogen")
    args = parser.parse_args(argv)
    if args.name == "history":
        return _history()
    if args.name == "copy":
        from evals.langfuse_runs import copy

        problem = copy(Settings(), load("full"))
        print(f"The cases were not copied to Langfuse: {problem}" if problem else "The cases are in Langfuse.")
        return int(problem is not None)
    if args.name == "review":
        return ask_person()
    if args.name == "agreement":
        return compare_judge(choose_models(Settings(), args.provider)[0], args.judge)
    if skipped := len(load("full", unfinished=True)):
        print(f"Skipped, because a person must still complete them: {skipped} unfinished case{'s' * (skipped > 1)}")
    cases, unfinished = (
        [case for case in load(args.name, unfinished) if args.case in (None, case["id"])] for unfinished in (False, True)
    )
    if unfinished and not cases:
        print("There is nothing else to run here. Write what the answer must do, and remove `unfinished`.")
        return 0
    if args.compare:
        return _compare(args)

    if args.offline:
        cases = [case for case in cases if case["feature"] in OFFLINE]
    if not cases:
        print("There is no such case.")
        return 1
    line, rules = _run(cases, args, _show)

    print()
    for feature, (passed, measured) in line["features"].items():
        print(f"{feature:14} {passed} of {measured} passed")
    for name, (right, total) in line["search"].items():
        print(f"{name}: {right} of {total} questions")
    if line["judges"]:
        print(f"judge: {', '.join(line['judges'])}")
    for title, names in (("failed", line["failed"]), ("not measured", line["not_measured"])):
        if names:
            print(f"{title}: {len(names)}", *names, sep="\n  ")
    if args.case or args.offline:  # this says nothing about a version
        return int(bool(line["failed"]))
    print("\nRules for a version")
    for rule in rules:
        print(f"  {rule.state:10} {rule.name}: {rule.explanation}")
    print(f"Result: {line['result']}")
    if all(case["feature"] in OFFLINE for case in cases):  # only live runs are saved
        return int(line["result"] == "failed")
    with RESULTS.open("a", encoding="utf-8") as file:
        file.write(json.dumps(line) + "\n")
    return int(line["result"] == "failed")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped. This run has no result.")
        sys.exit(130)
