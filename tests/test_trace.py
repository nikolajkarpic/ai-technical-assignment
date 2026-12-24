import asyncio
import json
import threading
from datetime import date
from decimal import Decimal

import pytest

from assistant.models import FailureReason, Label
from assistant.tracing.trace import (
    CODE_ALPHABET,
    CUT_MARK,
    TurnRecorder,
    find_record,
    read_records,
    write_record,
)

SECRET = "jane@example.com"


def mask(text):
    return text.replace(SECRET, "<EMAIL_1>")


def recorder(mask=mask, message="hi"):
    return TurnRecorder(chat_id=1, user_id="ceo", message=message, mask=mask)


def test_masks_everything(tmp_path):
    turn = recorder(message=f"find {SECRET}")
    turn.set(question=f"who is {SECRET}?", label=Label.allowed, model="m", cost_usd=0.5)
    with turn.step("tool", f"lookup {SECRET}", nested={"a": [SECRET, {SECRET: SECRET}]}) as step:
        step.detail["later"] = (SECRET,)
    turn.add_step("sql", "run", error=f"bad value {SECRET}")
    with pytest.raises(ValueError):
        with turn.step("tool", "boom"):
            raise ValueError(f"no row for {SECRET}")
    record = turn.finish("ok", reply=f"about {SECRET}")

    path = tmp_path / "logs" / "traces.jsonl"
    assert write_record(path, record)
    assert SECRET not in path.read_text(encoding="utf-8")
    assert record.steps[0].detail["nested"] == {"a": ["<EMAIL_1>", {"<EMAIL_1>": "<EMAIL_1>"}]}
    assert record.steps[0].detail["later"] == ["<EMAIL_1>"]
    assert record.steps[2].error == "ValueError: no row for <EMAIL_1>"
    assert record.question == "who is <EMAIL_1>?"
    assert read_records(path) == [record]


def test_message_and_cost():
    turn = recorder(message="raw")
    turn.set_message(f"from {SECRET}")
    assert turn.cost_usd == 0
    turn.add_step("model", "a", cost_usd=0.25)
    turn.add_step("query", "b")
    turn.add_step("model", "c", cost_usd=0.5)
    assert turn.cost_usd == 0.75
    turn.add_step("model", "d", cost_usd=None)
    assert turn.cost_usd is None  # one unknown price: the sum is unknown
    assert turn.finish("ok").message == "from <EMAIL_1>"


def test_credentials_removed():
    keys = ["sk-ant-api03-abcdefgh123", "AIza" + "x" * 35, "AQ." + "y" * 30]
    turn = recorder(message=" ".join(keys))
    turn.add_step(
        "model",
        "call",
        api_key="v1",
        headers={"Authorization": "v2", "accessToken": "v3", "x-goog-api-key": "v4"},
        password="v5",
        client_secret="v6",
        note=f"used {keys[0]}",
        input_tokens=10,
        output_tokens=20,
    )
    turn.add_usage(3, 4, 5)
    turn.add_usage(input_tokens=1, cached_tokens=1)
    record = turn.finish("ok")
    text = record.model_dump_json()
    assert not any(secret in text for secret in [*keys, "v1", "v2", "v3", "v4", "v5", "v6"])
    detail = record.steps[0].detail
    assert detail["input_tokens"] == 10 and detail["output_tokens"] == 20
    assert (record.input_tokens, record.output_tokens, record.bytes_scanned) == (4, 4, 5)
    assert record.cached_tokens == 1
    old = record.model_dump(exclude={"cached_tokens"})
    assert type(record).model_validate(old).cached_tokens == 0  # a trace from before


def test_cancelled_step():
    turn = recorder()

    async def run():
        with turn.step("model", "call"):
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run())
    record = turn.finish("stopped", FailureReason.stopped)
    assert record.steps[0].error == "CancelledError"
    assert record.steps[0].duration_ms >= 0


def test_odd_values(tmp_path):
    class Private:
        def __repr__(self):
            return SECRET

    class BadError(Exception):
        def __str__(self):
            raise RuntimeError

    loop = []
    loop.append(loop)
    turn = recorder()
    turn.add_step(
        "x",
        None,
        duration_ms="soon",
        obj=Private(),
        day=date(2026, 1, 2),
        money=Decimal("1.50"),
        label=Label.allowed,
        nan=float("nan"),
        huge=10**5000,
        raw=b"abc",
        loop=loop,
        surrogate="\ud800",
        long="a" * 5000,
        by_date={date(2026, 1, 2): 1},
    )
    with pytest.raises(BadError):
        with turn.step("x", "y"):
            raise BadError
    turn.add_usage(None, "7", float("inf"))
    turn.set(label="nonsense", cost_usd=object())
    record = turn.finish("bogus", "nonsense", reply=Private())

    detail = record.steps[0].detail
    assert detail["obj"] == "Private"
    assert (detail["day"], detail["money"], detail["label"]) == ("2026-01-02", "1.50", "allowed")
    assert (detail["nan"], detail["huge"], detail["raw"]) == ("nan", "int", "bytes")
    assert detail["long"] == "a" * 4000 + CUT_MARK
    assert detail["by_date"] == {"2026-01-02": 1}
    assert (record.status, record.failure) == ("failed", FailureReason.internal_error)
    assert record.label is None and record.input_tokens == 0 and record.reply == "Private"
    path = tmp_path / "t.jsonl"
    assert write_record(path, record)
    assert SECRET not in path.read_text(encoding="utf-8")
    json.loads(path.read_text(encoding="utf-8"))


def test_unknown_field(caplog):
    turn = recorder()
    turn.set(quesion="typo", question="kept")
    assert "quesion" in caplog.text
    assert turn.finish("ok").question == "kept"


def test_mask_fails():
    def broken(text):
        raise RuntimeError(text)

    turn = recorder(mask=broken, message=SECRET)
    turn.set(question=SECRET)
    turn.add_step("x", SECRET, error=SECRET, a={SECRET: SECRET, "other@x.com": 1})
    with pytest.raises(ValueError):
        with turn.step("x", "y"):
            raise ValueError(SECRET)
    record = turn.finish("ok", reply=SECRET)
    assert SECRET not in record.model_dump_json()
    assert record.message == record.reply == record.question == "[unavailable]"
    assert len(record.steps[0].detail["[unavailable]"]) == 2  # colliding keys are both kept


def test_finish_twice():
    turn = recorder()
    first = turn.finish("ok", reply="one")
    turn.add_step("x", "late")
    assert turn.finish("failed", FailureReason.bad_sql, reply="two") is first
    assert first.steps == []


def test_code_alphabet():
    assert not set("0O1IL") & set(CODE_ALPHABET)
    for _ in range(200):
        code = recorder().code
        assert len(code) == 6 and set(code) <= set(CODE_ALPHABET)


def test_write_failure(tmp_path):
    assert write_record(tmp_path, recorder().finish("ok")) is False
    assert read_records(tmp_path) == []
    assert read_records(tmp_path / "missing.jsonl") == []


def test_damaged_lines_and_find(tmp_path):
    path = tmp_path / "t.jsonl"
    first = recorder().finish("ok", reply="line\u2028separator")
    second = recorder().finish("ok").model_copy(update={"code": first.code})
    write_record(path, first)
    with path.open("ab") as file:
        file.write(b'not json\n\xff\xfe\n{"code": 1}\n{"half')
    write_record(path, second)  # must not be glued to the half line
    assert read_records(path) == [first, second]
    assert find_record(path, first.code.lower()) == second
    assert find_record(path, "000000") is None


def test_two_threads(tmp_path):
    path = tmp_path / "t.jsonl"
    record = recorder(message="m" * 4000).finish("ok")

    def write():
        for _ in range(100):
            assert write_record(path, record)

    threads = [threading.Thread(target=write) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert read_records(path) == [record] * 200
