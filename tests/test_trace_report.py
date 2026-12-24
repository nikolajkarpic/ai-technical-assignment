from datetime import UTC, datetime, timedelta, timezone
from io import StringIO

from rich.console import Console

from assistant.models import Step, TurnRecord
from assistant.tracing.report import Stats, compute_stats, stats_view, trace_view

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
