from datetime import UTC, datetime, timedelta, timezone
from io import StringIO

import pytest
from rich.console import Console

from assistant.models import Step, TurnRecord
from assistant.tracing.report import Stats, compute_stats, stats_view, trace_view
from tests.test_service import HELLO, broken, keys, make, no_waits, traces  # noqa: F401

SQL = (
    "SELECT p.brand, SUM(oi.sale_price) AS revenue FROM `bigquery-public-data.thelook_ecommerce."
    "order_items` AS oi JOIN products AS p ON p.id = oi.product_id WHERE p.brand IN ('Diesel') "
    "GROUP BY p.brand ORDER BY revenue DESC LIMIT 20"
)


def record(status="ok", **fields):
    values = dict(
        turn_id="t", code="K7M2QX", chat_id=3, user_id="ceo", message="hi", status=status,
        started_at=datetime(2026, 12, 23, 10, 30, tzinfo=UTC),
    )
    return TurnRecord(**values | fields)


def step(kind, name="x", **fields):
    return Step(kind=kind, name=name, **fields)


def render(view):
    out = StringIO()
    Console(width=80, file=out, color_system=None).print(view)
    return out.getvalue()


def test_trace_shows_header_steps_sql_and_reply():
    text = render(trace_view(record(
        "failed",
        failure="database_down",
        started_at=datetime(2026, 12, 23, 12, 30, tzinfo=timezone(timedelta(hours=2))),
        question="Revenue by brand?",
        duration_ms=1234,
        bytes_scanned=12_300_000,
        steps=[
            step("query", "revenue", duration_ms=340, error="Timeout", detail={"sql": SQL, "rows": 0}),
            step("brand_new_kind", "mystery", detail={"found": ["email"]}),
        ],
        reply="Sorry.",
    )))
    for expected in (
        "code: K7M2QX", "2026-12-23 10:30:00 UTC", "status: failed", "database_down",
        "total time: 1.2 s", "estimated cost: unknown", "data scanned: 12.3 MB",
        "1. query  revenue  340 ms", "error: Timeout", "2. brand_new_kind  mystery",
        'found: ["email"]', "Revenue by brand?", "Sorry.",
    ):
        assert expected in text
    assert "".join(SQL.split()) in "".join(text.split())  # wrapped, not cut off
    assert max(map(len, text.splitlines())) <= 80


def test_record_text_is_literal_and_has_no_escape_sequences():
    nasty = "[bold]x[/bold] [NAME_1] [/] \x1b[31mred\x1b[0m \x1b]0;title\x07\x9b2Jbell\x07\u202eend"
    text = render(trace_view(record(
        message=nasty, question=nasty, reply=nasty, model=nasty,
        steps=[step(nasty, nasty, error=nasty, detail={"sql": nasty, nasty: nasty, "n": [nasty]})],
    )))
    assert "[bold]x[/bold] [NAME_1] [/] red bellend" in text
    assert not [c for c in text if c != "\n" and (ord(c) < 32 or 127 <= ord(c) < 160 or c == "\u202e")]


def test_stats_figures():
    q = step("query")
    stats = compute_stats([
        record(duration_ms=100, cost_usd=0.001, input_tokens=10, cached_tokens=4, output_tokens=1,
               bytes_scanned=1000, steps=[q, q, step("retry")]),
        record("partial", duration_ms=200, cost_usd=0.0032, steps=[q, step("fallback")]),
        record("failed", failure="bad_sql", duration_ms=300, steps=[q]),
        record("refused", failure="blocked", label="malicious", duration_ms=400),
        record("stopped", failure="stopped", duration_ms=500),
        record("awaiting_confirmation", duration_ms=600, label="allowed"),
    ])
    assert stats.turns == 6
    assert stats.success_rate == 3 / 4
    assert stats.statuses["ok"] == 1 and stats.statuses["failed"] == 1
    assert stats.failures == {"bad_sql": 1, "blocked": 1, "stopped": 1}
    assert stats.blocked_by_label == {"malicious": 1}
    assert (stats.median_ms, stats.p95_ms) == (350, 600)
    assert (stats.retries, stats.fallbacks, stats.queries) == (1, 1, 4)
    assert stats.queries_per_answered_turn == 1.5
    assert (stats.input_tokens, stats.output_tokens, stats.bytes_scanned) == (10, 1, 1000)
    assert round(stats.cost_usd, 6) == 0.0042 and stats.unknown_cost_turns == 4
    text = render(stats_view(stats))
    for expected in ("10 in (4 from the cache), 1 out", "success rate: 75.0%", "$0.0042", "median: 350 ms", "1.0 KB"):
        assert expected in text


def test_small_and_empty_inputs():
    one = compute_stats([record("refused", duration_ms=7)])
    assert (one.median_ms, one.p95_ms, one.success_rate, one.cost_usd) == (7, 7, None, None)
    assert one.blocked_by_label == {"no label": 1}
    two = compute_stats([record(duration_ms=10), record(duration_ms=20)])
    assert (two.median_ms, two.p95_ms) == (15, 20)
    assert compute_stats([]) == Stats()
    assert render(stats_view(compute_stats([]))).strip() == "no turns recorded yet"


def test_sql_corrections_need_a_following_query():
    failed, good = step("query", error="FixableQuery: Unrecognized name"), step("query")
    stats = compute_stats([record(steps=[failed, good]), record(steps=[good, failed])])
    assert stats.sql_corrections == 1


def test_cost_and_time_per_user_model_and_kind():
    def call(kind, name, ms, cost):
        return step(kind, name, duration_ms=ms, detail={"input_tokens": 10, "output_tokens": 2, "cost_usd": cost})

    stats = compute_stats([
        record(duration_ms=100, cost_usd=0.04, input_tokens=30, output_tokens=6, steps=[
            call("safety check", "haiku", 10, 0.01), call("model", "sonnet", 20, 0.01), call("model", "sonnet", 40, 0.02),
        ]),
        record(duration_ms=300, cost_usd=0.02, steps=[call("model", "sonnet", 20, 0.02)]),
        record(user_id="diesel_manager", duration_ms=50, steps=[call("model", "new", 5, None), step("retry", "new")]),
    ])
    ceo, diesel = stats.by_user["ceo"], stats.by_user["diesel_manager"]
    assert (ceo.count, round(ceo.cost_usd, 6), ceo.input_tokens, ceo.median_ms) == (2, 0.06, 30, 200)
    assert (diesel.count, diesel.cost_usd, diesel.unknown_costs) == (1, None, 1)
    assert (round(stats.mean_cost_usd, 6), stats.p95_cost_usd) == (0.03, 0.04)
    sonnet = stats.by_model["sonnet"]
    assert (sonnet.count, round(sonnet.cost_usd, 6), sonnet.output_tokens) == (3, 0.05, 6)
    assert stats.by_model["new"].count == 1  # the failed attempt is a retry, not a call
    assert stats.mean_ms_by_kind == {"safety check": 10, "model": 85 / 3}
    text = " ".join(render(stats_view(stats)).split())
    assert "user ceo: $0.0600, $0.0300 per turn, 2 turns" in text
    assert "user diesel_manager: unknown, unknown per turn" in text and "1 without a cost" in text


def test_trace_overview_shows_calls_failures_and_flow():
    def model(*tools):
        return step("model", "sonnet", detail={"cost_usd": None, "tools": list(tools)})

    text = " ".join(render(trace_view(record(steps=[
        step("safety check", "haiku", detail={"cost_usd": 0.1, "tools": ["verdict"]}),
        step("retry", "sonnet", error="ModelHTTPError"),
        model("run_query"), step("query", "revenue", error="FixableQuery"),
        model("run_query"), step("query", "revenue"),
        model("reply"),
    ]))).split())
    for expected in (
        "model calls: haiku x1, sonnet x3", "model failures: sonnet ModelHTTPError x1",
        "tools called: run_query x2, reply x1", "failed tool calls: run_query x1",
        "flow: safety check > retry (failed) > model > run_query (failed) > model > run_query > model",
    ):
        assert expected in text


@pytest.mark.parametrize("case", ["personal", "company", "built-in", "store", "text"])
async def test_a_turn_records_which_tone_applied_and_never_its_text(make, monkeypatch, case):  # noqa: F811
    assistant = make(HELLO)
    store, secret = assistant._store, "Warm and direct, like a good colleague."
    if case in ("personal", "company"):
        store.add_company_tone("ceo", secret)
    if case == "personal":
        store.set_personal_tone("ceo", secret)
        saved = store.get_tones("ceo")[0].updated_at
        expected = f"personal, saved {saved:%Y-%m-%d %H:%M:%S} UTC"
    elif case == "company":
        expected = "company v1"
    elif case == "built-in":
        expected = "built-in"
    else:
        expected = "built-in (not readable)"
        if case == "store":
            monkeypatch.setattr(store, "get_tones", broken)
        else:  # saved before the check refused it
            secret = "Write to jane.doe@example.com"
            store.add_company_tone("ceo", secret)
    assert (await assistant.send(assistant.start("ceo"), "Hello")).status == "ok"
    (turn,) = traces(assistant)
    assert turn.tone == expected
    assert f"tone: {expected}" in render(trace_view(turn))
    assert secret not in assistant._settings.trace_path.read_text("utf-8")


def test_a_record_without_a_tone_loads_and_shows_as_before():
    old = record().model_dump(mode="json")
    del old["tone"]
    loaded = TurnRecord.model_validate(old)
    assert loaded.tone == "" and "tone:" not in render(trace_view(loaded))
