import asyncio
import logging
import sqlite3
import threading
import time

import pandas as pd
import pytest
from google.api_core import exceptions as api
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from assistant import service as module
from assistant.agent import NOT_SHOWN_TEXT, Outcome
from assistant.data import warehouse as warehouse_module
from assistant.llm.models import NoModelAvailable
from assistant.models import FailureReason, Reply, TurnResult
from assistant.safety.masking import Masker
from assistant.service import NOT_PROCESSED, Assistant, _End
from assistant.tracing.trace import read_records
from tests.conftest import scripted_model

SQL = "SELECT SUM(sale_price) AS revenue FROM order_items"
QUERY = ("run_query", {"sql": SQL, "purpose": "Checking revenue"})
HELLO = {"kind": "answer", "text": "Hello, how can I help?"}
ANSWER = {"kind": "answer", "text": "Revenue was $1,234."}
REPORT = {"kind": "report", "title": "Returns", "text": "Returns rose by 5%."}
SAVE = ("save_report", {"title": "Kept", "text": "Text"})
PRIVATE = "Did John Smith (jane.doe@example.com, 555-123-4567) buy jeans?"
SECRETS = ("John", "Smith", "jane.doe", "555-123")


def frame():
    return pd.DataFrame({"revenue": [1234.0]})


@pytest.fixture(autouse=True)
def no_waits(monkeypatch):
    monkeypatch.setattr(warehouse_module, "_RETRY_WAITS", (0, 0))


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    """What the check of the API keys finds. The real one is tested in test_llm.py."""
    found = []

    async def check(settings):
        if found and isinstance(found[0], Exception):
            raise found[0]
        return found

    monkeypatch.setattr(module, "check_keys", check)
    return found


def open_gate():
    """A gate model that allows every message and leaves it as it is."""

    def allow(messages, info):
        sent = messages[0].parts[0].content.rpartition("<message>")[2].removesuffix("</message>")
        args = {"label": "allowed", "reason": "sales", "question": sent}
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])

    return FunctionModel(allow)


@pytest.fixture
def make(settings, fake_runner):
    """An assistant with a scripted agent model. The safety check lets everything through."""

    def build(*steps, seen=None, **changes):
        used = settings.model_copy(update=changes)
        main = scripted_model(*steps, seen=seen)
        return Assistant(used, runner=fake_runner, main_model=main, gate_model=open_gate())

    return build


def stored(assistant, session):
    return assistant._store.list_messages(session.scope.user_id, session.chat_id)


def reports(assistant, session):
    return assistant._store.list_reports(session.scope.user_id)


def traces(assistant):
    return read_records(assistant._settings.trace_path)


def everything_on_disk(assistant):
    used = assistant._settings
    return (used.database_path.read_bytes() + used.trace_path.read_bytes()).decode("utf-8", "replace")


async def stop_after(assistant, session, seconds, text="Revenue?"):
    task = asyncio.create_task(assistant.send(session, text))
    await asyncio.sleep(seconds)
    return assistant.stop(session), await task


async def stop_when(assistant, session, happened, text="Revenue?"):
    """Stops as soon as something has happened, however slow the computer is."""
    task = asyncio.create_task(assistant.send(session, text))
    async with asyncio.timeout(10):
        while not happened():
            await asyncio.sleep(0.01)
    return assistant.stop(session), await task


def broken(*args, **kwargs):
    raise sqlite3.OperationalError("locked John Smith")


# The normal way


async def test_answer(make, fake_runner):
    fake_runner.results, shown = [frame()], []
    assistant = make(QUERY, ANSWER)
    session = assistant.start("diesel_manager")
    result = await assistant.send(session, "Revenue\n in May?", shown.append)
    assert (result.status, result.reply.text, result.saved_report_id) == ("ok", ANSWER["text"], None)
    assert shown == ["Checking your question", "Checking revenue"]
    [record] = traces(assistant)
    assert (record.code, record.status, record.message) == (result.code, "ok", "Revenue\n in May?")
    assert [step.kind for step in record.steps] == [
        "mask",
        "gate",
        "safety check",
        "model",
        "query",
        "model",
        "save",
    ]
    assert [(m.role, m.text, m.status) for m in stored(assistant, session)] == [
        ("user", "Revenue\n in May?", "ok"),
        ("assistant", ANSWER["text"], "ok"),
    ]
    assert "IN ('Diesel')" in fake_runner.executed[0]


async def test_steps_run_in_order(make, monkeypatch):
    order, assistant = [], make(HELLO)

    def spy(owner, name):
        real = getattr(owner, name)

        def call(*args, **kwargs):
            order.append(name)
            return real(*args, **kwargs)

        monkeypatch.setattr(owner, name, call)

    session = assistant.start("ceo")
    for owner, name in (
        (assistant, "_blocked"),
        (session._masker, "mask"),
        (assistant, "_check"),
        (module, "run_analyst"),
        (assistant, "_store_messages"),
        (module, "write_record"),
    ):
        spy(owner, name)
    await assistant.send(session, "Hi")
    # The second look is for a block that another session caused during the check.
    assert order == ["_blocked", "mask", "_check", "_blocked", "run_analyst", "_store_messages", "write_record"]


async def test_the_agent_gets_only_the_rewritten_question(make, monkeypatch):
    seen = []
    assistant = make(HELLO, seen=seen)

    async def rewrite(session, turn):
        return "Rewritten question"

    monkeypatch.setattr(assistant, "_check", rewrite)
    await assistant.send(assistant.start("ceo"), "Original words")
    assert "Rewritten question" in seen[0] and "Original words" not in seen[0]
    assert traces(assistant)[0].question == "Rewritten question"


async def test_chat_title(make):
    assistant = make(HELLO, HELLO)
    session = assistant.start("ceo")
    await assistant.send(session, "What did John Smith\nbuy? " + "x" * 100)
    await assistant.send(session, "Second")
    [chat] = assistant._store.list_chats("ceo")
    assert chat.title.startswith("What did [NAME_1] buy? xxx") and len(chat.title) == 60


async def test_question_choices_are_stored(make):
    assistant = make({"kind": "question", "text": "What does best mean?", "choices": ["Total spend", "Orders"]})
    session = assistant.start("ceo")
    assert (await assistant.send(session, "Best customers?")).status == "ok"
    assert assistant._recent(session)[1] == ("assistant", "What does best mean?\n\n- Total spend\n- Orders")


# Refusals


async def test_blocked_user(make, monkeypatch):
    seen = []
    assistant = make(HELLO, seen=seen)
    monkeypatch.setattr(assistant, "_blocked", lambda session: "Please wait 5 minutes.")
    session = assistant.start("ceo")
    result = await assistant.send(session, PRIVATE)
    assert (result.status, result.message) == ("refused", "Please wait 5 minutes.")
    [record] = traces(assistant)
    assert (record.failure, record.message, record.steps) == (FailureReason.blocked, NOT_PROCESSED, [])
    assert seen == [] and stored(assistant, session) == []


async def test_the_check_can_refuse_with_a_fixed_text(make, monkeypatch):
    assistant = make()

    async def refuse(session, turn):
        raise _End("refused", "I can only help with sales.")

    monkeypatch.setattr(assistant, "_check", refuse)
    session = assistant.start("ceo")
    result = await assistant.send(session, "Tell me a joke")
    assert (result.status, result.message) == ("refused", "I can only help with sales.")
    assert [m.text for m in stored(assistant, session)] == ["Tell me a joke", "I can only help with sales."]
    assert traces(assistant)[0].steps[1].error is None


@pytest.mark.parametrize(("text", "part"), [(" \n", "type a question"), (PRIVATE + "x" * 2000, "limit is 2,000")])
async def test_empty_and_long_messages(make, monkeypatch, text, part):
    assistant = make()
    session = assistant.start("ceo")
    monkeypatch.setattr(session._masker, "mask", broken)
    result = await assistant.send(session, text)
    assert result.status == "refused" and part in result.message
    assert stored(assistant, session) == [] and traces(assistant)[0].message == NOT_PROCESSED
    assert not any(secret in everything_on_disk(assistant) for secret in SECRETS)


async def test_masking_fails(make, monkeypatch, caplog):
    seen = []
    assistant = make(HELLO, seen=seen)
    session = assistant.start("ceo")
    monkeypatch.setattr(session._masker, "mask", broken)
    result = await assistant.send(session, PRIVATE)
    assert result.status == "failed" and result.code in result.message
    [record] = traces(assistant)
    assert (record.message, record.steps[0].error) == (NOT_PROCESSED, "OperationalError")
    assert seen == [] and stored(assistant, session) == []
    assert not any(secret in everything_on_disk(assistant) + caplog.text for secret in SECRETS)


async def test_private_values_appear_nowhere(make, fake_runner, caplog):
    caplog.set_level(logging.DEBUG)
    seen, shown = [], []
    fake_runner.results = [frame()]
    leak = {"kind": "answer", "text": "John Smith did."}
    fine = {"kind": "answer", "text": "I can only look up customers by ID."}
    guessed = ("save_report", {"title": "About John Smith", "text": "Text"})
    assistant = make(QUERY, leak, guessed, fine, HELLO, seen=seen)
    session = assistant.start("ceo")
    result = await assistant.send(session, PRIVATE, shown.append)
    await assistant.send(session, "Thanks")
    assert result.reply.text == fine["text"]
    assert "[NAME_1]" in seen[0] and "[EMAIL_1]" in seen[0] and "[PHONE_1]" in seen[0]
    outputs = [seen[0], seen[-1], everything_on_disk(assistant), result.model_dump_json(), repr(session), caplog.text]
    for text in (*outputs, *shown):
        assert not any(secret in text for secret in SECRETS)


async def test_last_check_of_the_reply(make, monkeypatch):
    assistant = make()

    async def careless(question, history, deps, model):
        reply = Reply(kind="report", title="T", text="Mail jane.doe@example.com")
        return Outcome(reply=reply, messages=[])

    monkeypatch.setattr(module, "run_analyst", careless)
    session = assistant.start("ceo")
    result = await assistant.send(session, "Report")
    assert result.status == "failed" and NOT_SHOWN_TEXT in result.message
    assert reports(assistant, session) == [] and "jane.doe" not in everything_on_disk(assistant)


# Reports


async def test_a_complete_report_is_saved(make, fake_runner):
    fake_runner.results, seen = [frame()], []
    second = {**REPORT, "title": "Returns, short", "version_of": 1}
    assistant = make(QUERY, REPORT, second, {**second, "version_of": 99}, seen=seen)
    session = assistant.start("ceo")
    results = [await assistant.send(session, text) for text in ("Report", "Shorter", "Shorter again")]
    assert [(r.status, r.saved_report_id) for r in results] == [("ok", 1), ("ok", 2), ("ok", 3)]
    assert "saved as report number 1" in seen[2]
    versions = [assistant._store.get_report("ceo", number).version_of for number in (1, 2, 3)]
    assert versions == [None, 1, None]


async def test_an_incomplete_report_is_not_saved(make, fake_runner):
    fake_runner.results = [frame()]
    assistant = make(QUERY, {**REPORT, "missing": "October"})
    session = assistant.start("ceo")
    result = await assistant.send(session, "Report")
    assert (result.status, result.saved_report_id, result.reply.missing) == ("partial", None, "October")
    assert reports(assistant, session) == []


async def test_saved_by_the_tool(make, fake_runner):
    fake_runner.results = [frame()]
    same = ("save_report", {"title": REPORT["title"], "text": REPORT["text"]})
    assistant = make(SAVE, HELLO, QUERY, same, REPORT)
    session = assistant.start("ceo")
    assert (await assistant.send(session, "Save that")).saved_report_id == 1
    assert (await assistant.send(session, "Make and save a report")).saved_report_id == 2
    assert len(reports(assistant, session)) == 2  # not saved twice


# History


async def test_history_reaches_the_model(make, fake_runner):
    fake_runner.results, seen = [frame()], []
    assistant = make(QUERY, ANSWER, HELLO, HELLO, seen=seen, history_turns=1)
    session = assistant.start("diesel_manager")
    await assistant.send(session, "Revenue in May?")
    await assistant.send(session, "And June?")
    await assistant.send(session, "And July?")
    assert "Revenue in May?" in seen[2] and "1234.0" in seen[2]
    assert "And June?" in seen[3] and "Revenue in May?" not in seen[3]  # only the last turn
    assert len(assistant._recent(session)) == 6


async def test_no_history_after_a_brand_change(make, ceo):
    seen = []
    assistant = make(HELLO, HELLO, seen=seen)
    session = assistant.start("ceo")
    await assistant.send(session, "Company secret?")
    session._scope = ceo.model_copy(update={"all_brands": False, "brands": ("Diesel",)})
    await assistant.send(session, "And now?")
    assert "Company secret?" not in seen[1] and assistant._recent(session) == []


async def test_damaged_history_is_skipped(make):
    seen = []
    assistant = make(HELLO, HELLO, seen=seen)
    session = assistant.start("ceo")
    await assistant.send(session, "First")
    assistant._store.add_message("ceo", session.chat_id, "t", "assistant", "x", model_history="{broken")
    assert (await assistant.send(session, "Second")).status == "ok"
    assert "First" in seen[1]


# Stopping


async def test_second_message_meanwhile(make):
    assistant = make(0.2, HELLO)
    session = assistant.start("ceo")
    first = asyncio.create_task(assistant.send(session, "One"))
    await asyncio.sleep(0.05)
    second = await assistant.send(session, "Two")
    assert (second.status, second.message) == ("refused", module.BUSY_TEXT)
    assert (await first).status == "ok"
    assert len(stored(assistant, session)) == 2


async def test_stop_while_the_model_works(make):
    assistant = make(5.0, REPORT, HELLO)
    session = assistant.start("ceo")
    assert assistant.stop(session) is False
    stopped, result = await stop_after(assistant, session, 0.1)
    assert stopped and (result.status, result.message) == ("stopped", module.STOPPED_TEXT)
    assert [m.status for m in stored(assistant, session)] == ["stopped", "stopped"]
    [record] = traces(assistant)
    assert (record.status, record.failure, record.code) == ("stopped", FailureReason.stopped, result.code)
    assert reports(assistant, session) == [] and assistant.stop(session) is False


async def test_stop_during_masking(make, monkeypatch):
    """The thread goes on, so the next message of the session has to wait for it."""
    assistant = make(HELLO)
    session = assistant.start("ceo")
    real, order = session._masker.mask, []

    def slow(text):
        order.append("start")
        time.sleep(0.3)
        masked = real(text)
        order.append("end")
        return masked

    monkeypatch.setattr(session._masker, "mask", slow)
    _, result = await stop_after(assistant, session, 0.05, PRIVATE)
    assert result.status == "stopped" and stored(assistant, session) == []
    assert traces(assistant)[0].message == NOT_PROCESSED
    assert (await assistant.send(session, "Hi")).status == "ok"
    assert order == ["start", "end"] * 2
    assert not any(secret in everything_on_disk(assistant) for secret in SECRETS)


async def test_masking_does_not_block_the_event_loop(make, monkeypatch):
    assistant = make(HELLO)
    session = assistant.start("ceo")
    threads = []
    monkeypatch.setattr(session._masker, "mask", lambda text: threads.append(threading.current_thread()) or text)
    await assistant.send(session, "Hi")
    assert len(threads) == 1 and threads[0] is not threading.main_thread()


async def test_stop_during_the_check(make, monkeypatch):
    seen = []
    assistant = make(HELLO, seen=seen)
    monkeypatch.setattr(assistant, "_check", lambda session, turn: asyncio.sleep(5))
    _, result = await stop_after(assistant, assistant.start("ceo"), 0.1)
    assert result.status == "stopped" and seen == []


async def test_stop_during_a_query(make, fake_runner, monkeypatch):
    monkeypatch.setattr(fake_runner, "execute_query", lambda sql: time.sleep(0.4) or frame())
    assistant = make([QUERY, SAVE], REPORT, HELLO)
    session = assistant.start("ceo")
    _, result = await stop_after(assistant, session, 0.2)
    assert result.status == "stopped"
    await asyncio.sleep(0.4)
    assert reports(assistant, session) == []


async def test_stop_keeps_what_was_saved_before(make):
    assistant = make(SAVE, 5.0, HELLO)
    session = assistant.start("ceo")
    _, result = await stop_when(assistant, session, lambda: reports(assistant, session))
    assert (result.status, result.saved_report_id) == ("stopped", 1)


async def test_stop_at_any_moment_is_consistent(make, fake_runner):
    """Stops later and later, counted in rounds of the event loop, until the answer comes first."""
    rounds, result = 1, None  # after 0 rounds `send` has not begun, so there is nothing to stop
    while result is None or result.status == "stopped":
        fake_runner.results = [frame()]
        assistant = make(QUERY, REPORT)
        session = assistant.start("ceo")
        before = len(reports(assistant, session))
        task = asyncio.create_task(assistant.send(session, "Report"))
        for _ in range(rounds):
            await asyncio.sleep(0)
        stopped, result = assistant.stop(session), await task
        saved = len(reports(assistant, session)) - before
        statuses = [m.status for m in stored(assistant, session)]
        if stopped:
            assert (result.status, saved) == ("stopped", 0) and statuses in ([], ["stopped"] * 2)
        else:
            assert (result.status, saved, statuses) == ("ok", 1, ["ok"] * 2)
        assert traces(assistant)[-1].status == result.status
        rounds = rounds * 11 // 10 + 1
    assert rounds > 2


async def test_stop_when_the_answer_is_ready(make, monkeypatch):
    assistant = make(REPORT)
    session = assistant.start("ceo")
    answers = []

    async def ready(question, history, deps, model):
        # Runs after this turn's task has ended, and before `send` continues.
        asyncio.get_running_loop().call_soon(lambda: answers.append((session._task.done(), assistant.stop(session))))
        return Outcome(reply=Reply(**REPORT), messages=[_reply_message()])

    monkeypatch.setattr(module, "run_analyst", ready)
    result = await assistant.send(session, "Report")
    assert answers == [(True, False)] and (result.status, result.saved_report_id) == ("ok", 1)


async def test_a_swallowed_stop_still_counts(make, monkeypatch):
    assistant = make()

    async def stubborn(question, history, deps, model):
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            return Outcome(reply=Reply(**REPORT), messages=[_reply_message()])

    monkeypatch.setattr(module, "run_analyst", stubborn)
    session = assistant.start("ceo")
    stopped, result = await stop_after(assistant, session, 0.1)
    assert stopped and result.status == "stopped" and reports(assistant, session) == []


def _reply_message():
    from pydantic_ai.messages import ModelRequest, ToolReturnPart

    return ModelRequest(parts=[ToolReturnPart("reply", "Final result processed.", tool_call_id="c")])


async def test_cancelled_from_outside(make):
    assistant = make(5.0, REPORT, HELLO)
    session = assistant.start("ceo")
    caller = asyncio.create_task(assistant.send(session, "Report"))
    await asyncio.sleep(0.1)
    inner = session._task
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    assert inner.cancelled() and session._task is None
    assert traces(assistant)[0].status == "stopped" and reports(assistant, session) == []
    assert [m.status for m in stored(assistant, session)] == ["stopped", "stopped"]


# Failures


async def test_hard_time_limit(make, monkeypatch):
    monkeypatch.setattr(module, "_GRACE_S", 0.1)
    assistant = make(turn_timeout_s=0.1, query_phase_s=0.05)
    monkeypatch.setattr(assistant, "_check", lambda session, turn: asyncio.sleep(5))
    result = await assistant.send(assistant.start("ceo"), "Hi")
    assert result.status == "failed" and "too long" in result.message
    assert traces(assistant)[0].failure == FailureReason.limit_reached


async def test_model_down(make):
    assistant = make(ModelHTTPError(503, "claude", body="secret body"), HELLO)
    session = assistant.start("ceo")
    result = await assistant.send(session, "Hi")
    assert result.status == "failed" and result.message.startswith("The AI service is not available")
    assert result.code in result.message and "claude" not in result.message
    assert traces(assistant)[0].failure == FailureReason.model_down
    assert "secret body" not in everything_on_disk(assistant)
    assert (await assistant.send(session, "Hi")).status == "ok"  # the chat goes on


async def test_database_down(make, fake_runner):
    fake_runner.dry_runs = [api.ServiceUnavailable("down")] * 3
    assistant = make(QUERY, {"kind": "answer", "text": "The data cannot be reached."})
    result = await assistant.send(assistant.start("ceo"), "Revenue?")
    assert (result.status, traces(assistant)[0].failure) == ("partial", FailureReason.database_down)


async def test_no_database_login(settings, monkeypatch):
    assistant = Assistant(settings, main_model=scripted_model(HELLO), gate_model=open_gate())

    async def no_login():
        raise OSError("/home/someone/key.json")

    monkeypatch.setattr(assistant, "_connect", no_login)
    result = await assistant.send(assistant.start("ceo"), "Revenue?")
    assert result.message.startswith("The sales data cannot be reached")
    problems = (await assistant.check_setup()).problems
    assert len(problems) == 1 and "gcloud auth application-default login" in problems[0]
    assert "someone" not in problems[0]


async def test_unexpected_error(make, monkeypatch, caplog):
    assistant = make()

    async def fail(*args):
        raise RuntimeError("John Smith")

    monkeypatch.setattr(module, "run_analyst", fail)
    result = await assistant.send(assistant.start("ceo"), "Hi")
    assert result.status == "failed" and result.code in result.message
    assert traces(assistant)[0].failure == FailureReason.internal_error
    assert "RuntimeError" in caplog.text and "Smith" not in caplog.text + everything_on_disk(assistant)


async def test_storage_failures_do_not_lose_the_answer(make, fake_runner, monkeypatch, caplog):
    fake_runner.results = [frame()]
    assistant = make(QUERY, REPORT)
    session = assistant.start("ceo")
    monkeypatch.setattr(assistant._store, "save_report", broken)
    monkeypatch.setattr(assistant._store, "add_message", broken)
    monkeypatch.setattr(assistant._store, "model_history", broken)
    result = await assistant.send(session, "Report")
    assert (result.status, result.reply.text, result.saved_report_id) == ("partial", REPORT["text"], None)
    assert "could not be saved" in result.reply.missing
    [record] = traces(assistant)
    assert record.failure == FailureReason.internal_error
    assert [s.error for s in record.steps if s.kind == "save"] == ["OperationalError"] * 2
    assert "Smith" not in caplog.text


async def test_trace_failures_do_not_lose_the_answer(make, tmp_path, monkeypatch):
    assistant = make(HELLO, HELLO, trace_path=tmp_path)  # a folder cannot be written to
    session = assistant.start("ceo")
    assert (await assistant.send(session, "Hi")).reply.text == HELLO["text"]
    monkeypatch.setattr(module, "write_record", broken)
    assert (await assistant.send(session, "Hi")).reply.text == HELLO["text"]


async def test_broken_progress(make):
    assistant = make(HELLO)
    assert (await assistant.send(assistant.start("ceo"), "Hi", broken)).status == "ok"


# Setup and sessions


async def test_setup_is_ready(make):
    assistant = make()
    assert await assistant.check_setup() == module.Setup([], [])
    assert [scope.user_id for scope in assistant.executives()] == ["ceo", "calvin_klein_manager", "diesel_manager"]


async def test_setup_problems(settings, tmp_path, monkeypatch):
    bare = settings.model_copy(
        update={"gemini_api_key": None, "google_cloud_project": "", "executives_path": tmp_path / "none.toml"}
    )
    assistant = Assistant(bare)
    monkeypatch.setattr(Masker, "mask", broken)
    problems = (await assistant.check_setup()).problems
    for part in ("GEMINI_API_KEY", "GOOGLE_CLOUD_PROJECT", "word lists", "executives.toml"):
        assert sum(part in problem for problem in problems) == 1
    assert len(problems) == 4


async def test_setup_database_problem(make, fake_runner):
    fake_runner.dry_runs = [api.Unauthorized("test-key")]
    [problem] = (await make().check_setup()).problems
    assert "login is missing" in problem and "gcloud auth" in problem and "test-key" not in problem


@pytest.mark.parametrize("error", [api.Forbidden("no"), api.NotFound("no"), api.BadRequest("unknown project")])
async def test_setup_wrong_project(make, fake_runner, error):
    fake_runner.dry_runs = [error]
    setup = await make().check_setup()
    assert len(setup.problems) == 1 and "GOOGLE_CLOUD_PROJECT" in setup.problems[0] and setup.warnings == []


@pytest.mark.parametrize("error", [api.ServiceUnavailable("down"), ConnectionError("down")])
async def test_setup_goes_on_while_bigquery_is_down(make, fake_runner, error):
    fake_runner.dry_runs = [error] * 3
    assistant = make(HELLO)
    setup = await assistant.check_setup()
    assert setup.problems == [] and len(setup.warnings) == 1 and "BigQuery is not available" in setup.warnings[0]
    assert (await assistant.send(assistant.start("ceo"), "Hi")).status == "ok"


async def test_setup_wrong_keys(make, keys):
    keys.append("The API key in ANTHROPIC_API_KEY was not accepted.")
    assert await make().check_setup() == module.Setup([], keys)
    keys[:] = [NoModelAvailable("first", "second")]
    assert await make().check_setup() == module.Setup(["first", "second"], [])


async def test_no_key(settings, fake_runner):
    assistant = Assistant(settings.model_copy(update={"gemini_api_key": None}), runner=fake_runner)
    result = await assistant.send(assistant.start("ceo"), "Hi")
    assert result.status == "failed" and "not fully set up" in result.message


def test_start(make):
    assistant = make()
    session = assistant.start("diesel_manager")
    assert (session.scope.brands, repr(session)) == (("Diesel",), "Session(user_id='diesel_manager', chat_id=1)")
    for unknown in ("nobody", "", " ceo"):
        with pytest.raises(LookupError):
            assistant.start(unknown)
    for name in ("scope", "chat_id"):
        with pytest.raises(AttributeError):
            setattr(session, name, None)


async def test_two_sessions_run_at_the_same_time(make):
    assistant = make(0.1, HELLO, HELLO)
    one, two = assistant.start("ceo"), assistant.start("diesel_manager")
    results = await asyncio.gather(assistant.send(one, "Hi"), assistant.send(two, "Hi"))
    assert all(isinstance(result, TurnResult) and result.status == "ok" for result in results)


@pytest.mark.parametrize("queries", [False, True])
async def test_a_version_of_an_incomplete_report_stays_incomplete_without_new_data(make, fake_runner, queries):
    fake_runner.results = [frame()]
    shorter = {"kind": "report", "title": "Short", "text": "Fell.", "version_of": 1}
    assistant = make(("open_report", {"report_id": 1}), *([QUERY] if queries else []), shorter)
    session = assistant.start("ceo")
    assistant._store.save_report("ceo", session.chat_id, "Returns, incomplete", "Q3 is missing.", incomplete=True)
    await assistant.send(session, "Make report 1 shorter")
    assert assistant.list_reports(session)[0].incomplete is not queries
