"""What `trace <code>` and `stats` show (R7.8, R7.10). Built from the local trace records.

Record texts are only ever put into `Text` objects, never into Rich markup, and pass through
`clean_text` first.
"""

import json
import math
import re
import statistics
import unicodedata
from collections import Counter
from datetime import UTC
from typing import Any

from pydantic import BaseModel, Field
from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.text import Text

from assistant.models import PREVIEW_STEP, Label, Step, TurnRecord

# CSI, OSC and two-character escape sequences, in their 7-bit and 8-bit forms.
_ESCAPES = re.compile(
    r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c)?"
    r"|\x1b[ -/]*[0-~]"
)


def clean_text(value: Any) -> str:
    """Text that is safe to print: no escape sequences, control or invisible format characters."""
    text = _ESCAPES.sub("", str(value)).replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Cs"))


def _time(ms: float) -> str:
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def _size(count: int) -> str:
    if count < 1000:
        return f"{count} B"
    size = float(count)
    for unit in ("KB", "MB", "GB", "TB"):
        size /= 1000
        if size < 999.95 or unit == "TB":
            break
    return f"{size:.1f} {unit}"


def _cost(usd: float | None) -> str:
    if usd is None:
        return "unknown"
    return f"${usd:.6f}" if 0 < usd < 0.001 else f"${usd:.4f}"


def _line(label: str, value: Any) -> Text:
    return Text.assemble((f"{clean_text(label)}: ", "bold"), clean_text(value))


def _block(text: str, indent: int = 3) -> Padding:
    return Padding(Text(clean_text(text)), (0, 0, 0, indent))


def _detail(key: str, value: Any) -> Padding:
    if key == "bytes_scanned" and isinstance(value, int):
        value = _size(value)
    elif not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, default=str)
    return _block(f"{key}: {value}")


def _tool_name(step: Step) -> str | None:
    return {"query": "run_query", "tool": step.name}.get(step.kind)


def _overview(record: TurnRecord) -> list[tuple[str, str]]:
    """What was called, how often, what failed, and in which order."""
    steps = record.steps
    models = Counter(s.name for s in steps if "cost_usd" in s.detail)
    # A failed attempt at a model has an error and no answer, so no cost.
    failures = Counter(f"{s.name} {s.error}" for s in steps if s.error and s.kind in ("retry", "fallback"))
    tools = Counter(name for s in steps if s.kind == "model" for name in s.detail.get("tools", []))
    failed = Counter(_tool_name(s) for s in steps if s.error and _tool_name(s))

    def counts(values: Counter) -> str:
        return ", ".join(f"{name} x{count}" for name, count in values.items()) or "none"

    def label(step: Step) -> str:
        name = _tool_name(step) or (f"check: {step.name}" if step.kind == "check" else step.kind)
        return f"{name} (failed)" if step.error else name

    return [
        ("model calls", counts(models)),
        ("model failures", counts(failures)),
        ("tools called", counts(tools)),
        ("failed tool calls", counts(failed)),
        ("flow", " > ".join(map(label, steps)) or "none"),
    ]


def trace_view(record: TurnRecord, rating: tuple[str, str] | None = None) -> RenderableType:
    """One turn: header, message, steps in order, the reply and, if it was rated, the rating."""
    started = record.started_at
    if started.tzinfo:
        started = started.astimezone(UTC)
    header = [
        ("code", record.code),
        ("time", f"{started:%Y-%m-%d %H:%M:%S} UTC"),
        ("user", record.user_id),
        ("chat", record.chat_id),
        ("status", record.status),
        ("failure reason", record.failure or "none"),
        ("label", record.label or "none"),
        ("model", record.model or "none"),
        ("total time", _time(record.duration_ms)),
        ("tokens", f"{record.input_tokens} in ({record.cached_tokens} from the cache), {record.output_tokens} out"),
        ("estimated cost", _cost(record.cost_usd)),
        ("data scanned", _size(record.bytes_scanned)),
    ]
    if record.tone:
        header.append(("tone", record.tone))
    if record.memory:
        header.append(("memory", ", ".join(record.memory)))
    view: list[RenderableType] = [_line(name, value) for name, value in [*header, *_overview(record)]]
    view += [Text(), Text("message (masked)", "bold"), _block(record.message)]
    if record.question is not None:
        view += [Text("rewritten question", "bold"), _block(record.question)]

    view += [Text(), Text("steps", "bold")]
    if not record.steps:
        view.append(_block("none"))
    for number, step in enumerate(record.steps, 1):
        view.append(
            Text(clean_text(f"{number}. {step.kind}  {step.name}  {_time(step.duration_ms)}"), "cyan")
        )
        if step.error is not None:
            view.append(Padding(Text(clean_text(f"error: {step.error}"), "red"), (0, 0, 0, 3)))
        for key, value in step.detail.items():
            if key == "sql":
                view += [_block("sql:"), _block(str(value), 5)]
            else:
                view.append(_detail(key, value))

    view += [Text(), Text("reply", "bold"), _block("none" if record.reply is None else record.reply)]
    if rating is not None:
        value, comment = rating
        view += [Text(), _line("rating", value)]
        if comment:
            view += [Text("comment (masked)", "bold"), _block(comment)]
    return Group(*view)


class Usage(BaseModel):
    """What one user or one model used."""

    count: int = 0  # turns of a user, or calls of a model
    median_ms: float = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None  # sum of the known costs; None when none is known
    unknown_costs: int = 0


class Stats(BaseModel):
    turns: int = 0
    success_rate: float | None = None  # 0 to 1
    statuses: dict[str, int] = Field(default_factory=dict)
    failures: dict[str, int] = Field(default_factory=dict)
    blocked_by_label: dict[str, int] = Field(default_factory=dict)
    median_ms: float | None = None
    p95_ms: int | None = None
    retries: int = 0
    fallbacks: int = 0
    queries: int = 0
    sql_corrections: int = 0
    queries_per_answered_turn: float | None = None
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None  # sum of the known costs; None when none is known
    unknown_cost_turns: int = 0
    bytes_scanned: int = 0
    mean_cost_usd: float | None = None  # per turn with a known cost
    p95_cost_usd: float | None = None
    mean_ms_by_kind: dict[str, float] = Field(default_factory=dict)  # per turn that has such a step
    by_user: dict[str, Usage] = Field(default_factory=dict)
    by_model: dict[str, Usage] = Field(default_factory=dict)


# Steps that wait for something outside this program.
_TIMED_KINDS = ("safety check", "examples", "model", "query")


def _p95(ordered: list) -> Any:
    """Nearest rank."""
    return ordered[math.ceil(len(ordered) * 95 / 100) - 1]


def _usage(parts: list[dict[str, Any]]) -> Usage:
    costs = [part["cost_usd"] for part in parts if part.get("cost_usd") is not None]
    return Usage(
        count=len(parts),
        median_ms=statistics.median(part["duration_ms"] for part in parts),
        input_tokens=sum(part.get("input_tokens", 0) for part in parts),
        output_tokens=sum(part.get("output_tokens", 0) for part in parts),
        cost_usd=sum(costs) if costs else None,
        unknown_costs=len(parts) - len(costs),
    )


def _by_user(records: list[TurnRecord]) -> dict[str, Usage]:
    turns: dict[str, list] = {}
    for record in records:
        turns.setdefault(record.user_id, []).append(record.model_dump(exclude={"steps"}))
    return {user: _usage(parts) for user, parts in turns.items()}


def _by_model(records: list[TurnRecord]) -> dict[str, Usage]:
    calls: dict[str, list] = {}
    for step in (step for record in records for step in record.steps):
        if "cost_usd" in step.detail:  # every answered model call has it, also the safety check
            calls.setdefault(step.name, []).append(step.detail | {"duration_ms": step.duration_ms})
    return {model: _usage(parts) for model, parts in calls.items()}


def _mean_ms_by_kind(records: list[TurnRecord]) -> dict[str, float]:
    means = {}
    for kind in _TIMED_KINDS:
        turns = [[s.duration_ms for s in r.steps if s.kind == kind] for r in records]
        if sums := [sum(turn) for turn in turns if turn]:
            means[kind] = statistics.mean(sums)
    return means


def _corrections(record: TurnRecord) -> int:
    queries = [step for step in record.steps if step.kind == "query"]
    return sum(step.error is not None for step in queries[:-1])


def compute_stats(records: list[TurnRecord]) -> Stats:
    """The main figures.

    Success rate is (ok + partial + awaiting_confirmation) / turns that were not refused or
    stopped. Refused and stopped turns are left out because they are not failures of the system:
    the safety check or the user ended them on purpose. It is None when no turn is left.

    Median and 95th percentile (nearest rank) cover all turns. Queries per answered turn counts
    the queries of ok and partial turns only. A SQL correction is a failed query that the model followed
    with another one in the same turn.

    A tone preview is not a turn: it only adds to the total tokens and cost, the retries and fallbacks
    and the figures of each model.
    """
    every = records
    records = [r for r in every if not any(s.kind == PREVIEW_STEP for s in r.steps)]
    if not every:
        return Stats()
    statuses = Counter(r.status for r in records)
    judged = len(records) - statuses["refused"] - statuses["stopped"]
    succeeded = statuses["ok"] + statuses["partial"] + statuses["awaiting_confirmation"]
    durations = sorted(r.duration_ms for r in records)
    kinds = Counter(s.kind for r in every for s in r.steps)
    answered = [r for r in records if r.status in ("ok", "partial")]
    costs = sorted(r.cost_usd for r in records if r.cost_usd is not None)
    return Stats(
        turns=len(records),
        success_rate=succeeded / judged if judged else None,
        statuses=dict(statuses),
        failures=dict(Counter(r.failure.value for r in records if r.failure)),
        blocked_by_label=dict(
            Counter(
                r.label.value if r.label else "no label"
                for r in records
                if r.status == "refused" or r.label not in (None, Label.allowed)
            )
        ),
        median_ms=statistics.median(durations) if durations else None,
        p95_ms=_p95(durations) if durations else None,
        retries=kinds["retry"],
        fallbacks=kinds["fallback"],
        queries=kinds["query"],
        sql_corrections=sum(_corrections(r) for r in records),
        queries_per_answered_turn=(
            sum(s.kind == "query" for r in answered for s in r.steps) / len(answered)
            if answered
            else None
        ),
        input_tokens=sum(r.input_tokens for r in every),
        cached_tokens=sum(r.cached_tokens for r in every),
        output_tokens=sum(r.output_tokens for r in every),
        cost_usd=sum(r.cost_usd or 0 for r in every) if any(r.cost_usd is not None for r in every) else None,
        unknown_cost_turns=len(records) - len(costs),
        bytes_scanned=sum(r.bytes_scanned for r in records),
        mean_cost_usd=statistics.mean(costs) if costs else None,
        p95_cost_usd=_p95(costs) if costs else None,
        mean_ms_by_kind=_mean_ms_by_kind(records),
        by_user=_by_user(records),
        by_model=_by_model(every),
    )


def stats_view(stats: Stats, ratings: dict[str, int] | None = None) -> RenderableType:
    """`ratings` are the numbers of good and bad ratings; None if they could not be read."""
    rated = [] if ratings is None else [("ratings", f"good {ratings['good']}, bad {ratings['bad']}")]
    if not stats.turns and not stats.by_model:  # tone previews alone have costs too
        return Group(Text("no turns recorded yet"), *(_line(name, value) for name, value in rated))

    def counts(values: dict[str, int]) -> str:
        ordered = sorted(values.items(), key=lambda item: (-item[1], item[0]))
        return ", ".join(f"{name} {count}" for name, count in ordered) or "none"

    def usages(title: str, unit: str, values: dict[str, Usage]) -> list[tuple[str, str]]:
        ordered = sorted(values.items(), key=lambda item: (-(item[1].cost_usd or 0), item[0]))
        rows = []
        for name, used in ordered:
            known = used.count - used.unknown_costs
            each = _cost(None if used.cost_usd is None else used.cost_usd / known)
            text = (
                f"{_cost(used.cost_usd)}, {each} per {unit}, {used.count} {unit}s, "
                f"{used.input_tokens} tokens in, {used.output_tokens} out, median {_time(used.median_ms)}"
            )
            rows.append((f"{title} {name}", text + (f", {used.unknown_costs} without a cost" if used.unknown_costs else "")))
        return rows

    rate, median, p95 = stats.success_rate, stats.median_ms, stats.p95_ms
    per_turn = stats.queries_per_answered_turn
    rows = [
        ("turns", stats.turns),
        ("success rate", "n/a" if rate is None else f"{rate:.1%}"),
        ("statuses", counts(stats.statuses)),
        ("failure reasons", counts(stats.failures)),
        ("blocked or refused", counts(stats.blocked_by_label)),
        ("time to answer, median", "n/a" if median is None else _time(median)),
        ("time to answer, 95th percentile", "n/a" if p95 is None else _time(p95)),
        *((f"{kind} time per turn, mean", _time(ms)) for kind, ms in stats.mean_ms_by_kind.items()),
        ("retries", stats.retries),
        ("fallbacks", stats.fallbacks),
        ("queries", stats.queries),
        ("SQL corrections", stats.sql_corrections),
        ("queries per answered turn", "n/a" if per_turn is None else f"{per_turn:.1f}"),
        ("tokens", f"{stats.input_tokens} in ({stats.cached_tokens} from the cache), {stats.output_tokens} out"),
        ("estimated cost", _cost(stats.cost_usd)),
        ("turns with unknown cost", stats.unknown_cost_turns),
        ("cost per turn, mean", _cost(stats.mean_cost_usd)),
        ("cost per turn, 95th percentile", _cost(stats.p95_cost_usd)),
        *usages("user", "turn", stats.by_user),
        *usages("model", "call", stats.by_model),
        ("data scanned", _size(stats.bytes_scanned)),
        *rated,
    ]
    return Group(*(_line(name, value) for name, value in rows))
