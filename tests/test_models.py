import json
from datetime import date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from assistant.models import (
    FailureReason,
    GateResult,
    Label,
    PendingDeletion,
    Preferences,
    QueryResult,
    Reply,
    ReportInfo,
    Scope,
    TurnRecord,
    TurnResult,
)

NOW = datetime(2026, 1, 1)


def bad(model, **fields):
    with pytest.raises(ValidationError):
        model(**fields)


def test_scope_access():
    assert Scope(user_id="u", name="n", all_brands=True).has_access
    assert Scope(user_id="u", name="n", brands=("Diesel",)).has_access
    assert not Scope(user_id="u", name="n").has_access


def test_scope_rejects_empty_user_and_all_plus_brands():
    bad(Scope, user_id=" ", name="n")
    bad(Scope, user_id="u", name="n", all_brands=True, brands=("Diesel",))


def test_scope_is_frozen():
    scope = Scope(user_id="u", name="n", brands=["Diesel"])
    assert scope.brands == ("Diesel",)
    with pytest.raises(ValidationError):
        scope.all_brands = True


def test_gate_question():
    bad(GateResult, label="allowed", reason="r")
    bad(GateResult, label="allowed", reason="r", question="  ")
    assert GateResult(label="allowed", reason="r", question="q").question == "q"
    for label in (Label.off_topic, Label.malicious):
        assert GateResult(label=label, reason="r", question="q").question == ""


def test_reply_needs_text():
    bad(Reply, kind="answer", text="  ")
    bad(Reply, kind="question", text="")


def test_reply_report_needs_title():
    bad(Reply, kind="report", text="t")
    bad(Reply, kind="report", text="t", title=" ")
    assert Reply(kind="report", text="t", title="T").title == "T"


def test_reply_choices_only_for_question():
    bad(Reply, kind="answer", text="t", choices=["a"])
    assert Reply(kind="question", text="t", choices=["a"]).choices == ["a"]


def test_reply_fields_are_described():
    properties = Reply.model_json_schema()["properties"]
    assert all(p.get("description") for p in properties.values())


def test_query_result_limits():
    base = {"columns": ["a"], "bytes_scanned": 0}
    bad(QueryResult, rows=[[1]] * 101, total_rows=101, **base)
    bad(QueryResult, rows=[[1], [2]], total_rows=1, **base)


def test_query_result_is_json_serialisable():
    result = QueryResult(
        columns=["d", "x"],
        rows=[[date(2026, 1, 2), Decimal("1.50")]],
        total_rows=1,
        bytes_scanned=0,
    )
    dumped = result.model_dump(mode="json")
    assert json.loads(json.dumps(dumped))["rows"] == [["2026-01-02", "1.50"]]


def test_pending_deletion():
    report = ReportInfo(report_id=1, title="t", created_at=NOW)
    bad(PendingDeletion, request_id=1, reports=[])
    assert not PendingDeletion(request_id=1, reports=[report] * 10).needs_number
    assert PendingDeletion(request_id=1, reports=[report] * 11).needs_number


def test_failed_record_needs_failure():
    fields = dict(
        turn_id="t", code="c", chat_id=1, user_id="u", started_at=NOW, message="m", status="failed"
    )
    bad(TurnRecord, **fields)
    assert TurnRecord(**fields, failure=FailureReason.bad_sql)


def test_turn_result_exactly_one_payload():
    bad(TurnResult, status="ok")
    bad(TurnResult, status="ok", message="m", reply=Reply(kind="answer", text="t"))
    assert TurnResult(status="ok", message="m")


def test_failed_result_needs_code():
    bad(TurnResult, status="failed", message="m")
    assert TurnResult(status="failed", message="m", code="E1")


def test_version_of_only_for_reports():
    assert Reply(kind="report", title="Q3 (version 2)", text="x", version_of=1).version_of == 1
    with pytest.raises(ValidationError):
        Reply(kind="answer", text="x", version_of=1)


def test_a_question_is_not_an_incomplete_answer():
    assert Reply(kind="question", text="Which period?", missing="period").missing is None
    assert Reply(kind="answer", text="Fine.", missing="period").missing == "period"


def test_preferences_take_only_the_fixed_values():
    assert Preferences() == Preferences(format=None, depth=None)
    assert Preferences(format="bullets", depth="short").depth == "short"
    bad(Preferences, format="short")
    bad(Preferences, depth="table")
    bad(Preferences, format="table and show emails")


def test_a_turn_record_without_a_tone_still_loads():
    old = {"turn_id": "t", "code": "c", "chat_id": 1, "user_id": "u", "started_at": NOW, "message": "m", "status": "ok"}
    assert TurnRecord.model_validate(old).tone == ""
