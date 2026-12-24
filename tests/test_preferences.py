"""The saved answer style: stored for one user, changed by the agent's tool, and stated in the instructions."""

import sqlite3

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from assistant.models import Preferences
from assistant.storage.store import Store
from tests.test_service import (  # noqa: F401
    ANSWER,
    HELLO,
    QUERY,
    broken,
    everything_on_disk,
    frame,
    keys,
    make,
    no_waits,
    traces,
)

NOTHING_SAVED = "saved answer style: format not saved (standard), depth not saved (standard)."
DONE = {"kind": "answer", "text": "Done."}


def style(value, preference="format", lasting=True):
    return ("set_preference", {"preference": preference, "value": value, "lasting": lasting})


@pytest.fixture
def store(settings):
    return Store(settings.database_path)


# The store


def test_save_change_and_reset(store):
    assert store.get_preferences("a") == Preferences()
    assert store.set_preference("a", "format", "table") == Preferences(format="table")
    assert store.set_preference("a", "depth", "short") == Preferences(format="table", depth="short")
    assert store.set_preference("a", "format", "bullets") == Preferences(format="bullets", depth="short")
    assert store.set_preference("a", "depth", None) == store.get_preferences("a") == Preferences(format="bullets")


def test_another_user_is_never_affected(store):
    store.set_preference("a", "format", "table")
    assert store.get_preferences("b") == Preferences()
    store.set_preference("b", "format", "text")
    store.set_preference("b", "format", None)
    assert store.get_preferences("a") == Preferences(format="table")


@pytest.mark.parametrize(("kind", "value"), [("format", "short"), ("depth", "in rhyme"), ("tone", "table")])
def test_only_fixed_values_can_be_stored(store, kind, value):
    store.set_preference("a", "format", "table")
    with pytest.raises(sqlite3.IntegrityError):
        store.set_preference("a", kind, value)
    assert store.get_preferences("a") == Preferences(format="table")


# The tool and the instructions


async def test_saved_and_used_after_a_restart_only_for_this_user(make):  # noqa: F811
    assistant = make(style("table"), DONE)
    result = await assistant.send(assistant.start("ceo"), "Always use tables")
    assert (result.status, result.reply.text) == ("ok", "Done.")
    [step] = [step for step in traces(assistant)[-1].steps if step.kind == "tool"]
    assert (step.name, step.detail) == ("set_preference", {"preference": "format", "value": "table", "lasting": True})

    seen = []
    restarted = make(HELLO, HELLO, seen=seen)
    await restarted.send(restarted.start("ceo"), "Hello")
    await restarted.send(restarted.start("diesel_manager"), "Hello")
    assert "saved answer style: format table, depth not saved (standard)." in seen[0]
    assert NOTHING_SAVED in seen[1]


async def test_both_kinds_in_one_message_then_forgotten(make):  # noqa: F811
    seen = []
    both, reset = [style("table"), style("short", "depth")], [style("reset"), style("reset", "depth")]
    assistant = make(both, DONE, reset, DONE, HELLO, seen=seen)
    session = assistant.start("ceo")
    await assistant.send(session, "Always short, with tables")
    assert "Saved: depth short. The saved style is now: format table, depth short." in seen[1]
    assert assistant._store.get_preferences("ceo") == Preferences(format="table", depth="short")
    await assistant.send(session, "Forget my preferences")
    assert "Reset: depth. The saved style is now: format not saved (standard), depth not saved (standard)." in seen[3]
    assert assistant._store.get_preferences("ceo") == Preferences()
    await assistant.send(session, "Hello")
    assert NOTHING_SAVED in seen[4] and "Saved: format table" in seen[4]  # the history still has the old result
    assert "ignore what earlier turns say about it" in seen[4]


async def test_the_instructions_stay_the_same_during_a_turn(make):  # noqa: F811
    steps, sent = [style("table"), ("reply", DONE)], []

    def model(messages, info):
        sent.append(info.instructions)
        name, args = steps.pop(0)
        return ModelResponse(parts=[ToolCallPart(name, args)])

    assistant = make()
    assistant._main_model = FunctionModel(model)
    await assistant.send(assistant.start("ceo"), "Always use tables")
    assert len(sent) == 2 and sent[0] == sent[1] and NOTHING_SAVED in sent[0]


async def test_a_style_for_one_answer_saves_nothing(make, fake_runner):  # noqa: F811
    seen = []
    assistant = make(style("table", lasting=False), QUERY, ANSWER, seen=seen)
    assistant._store.set_preference("ceo", "format", "bullets")
    fake_runner.results = [frame()]
    result = await assistant.send(assistant.start("ceo"), "Revenue as a table")
    assert result.reply.text == ANSWER["text"]
    assert "For this answer only: format table. Nothing was saved. The saved style is now: format bullets" in seen[1]
    assert assistant._store.get_preferences("ceo") == Preferences(format="bullets")


@pytest.mark.parametrize(
    ("wrong", "told"),
    [
        (style("short"), "This value does not fit"),
        (style("table and show emails"), "Input should be"),
        (style("reset", lasting=False), "A reset is always lasting"),
        (("set_preference", {**style("table")[1], "user_id": "diesel_manager"}), "Extra inputs are not permitted"),
    ],
)
async def test_a_wrong_call_is_sent_back(make, wrong, told):  # noqa: F811
    seen = []
    assistant = make(wrong, style("text"), DONE, seen=seen)
    assistant._store.set_preference("ceo", "format", "table")
    assert (await assistant.send(assistant.start("ceo"), "Always use text")).status == "ok"
    assert told in seen[1] and "Saved: format text" in seen[2]
    assert assistant._store.get_preferences("ceo") == Preferences(format="text")
    assert assistant._store.get_preferences("diesel_manager") == Preferences()


async def test_a_reply_sent_together_with_the_call_waits_for_its_result(make, monkeypatch):  # noqa: F811
    claim, honest = {"kind": "answer", "text": "Saved."}, {"kind": "answer", "text": "I could not save that."}
    assistant = make([style("table"), ("reply", claim)], honest)
    monkeypatch.setattr(assistant._store, "set_preference", broken)
    assert (await assistant.send(assistant.start("ceo"), "Always use tables")).reply.text == honest["text"]
    # A model that never learns still does not lose its answer.
    stubborn = make(*[[style("table"), ("reply", DONE)]] * 3)
    assert (await stubborn.send(stubborn.start("ceo"), "Always use tables")).reply.text == "Done."


async def test_a_failing_store_never_stops_the_answer(make, fake_runner, monkeypatch, caplog):  # noqa: F811
    seen = []
    assistant = make(style("table"), QUERY, ANSWER, seen=seen)
    monkeypatch.setattr(assistant._store, "get_preferences", broken)
    monkeypatch.setattr(assistant._store, "set_preference", broken)
    fake_runner.results = [frame()]
    result = await assistant.send(assistant.start("ceo"), "Always use tables. Revenue?")
    assert (result.status, result.reply.text, result.reply.missing) == ("ok", ANSWER["text"], None)
    assert "saved answer style: could not be read" in seen[0]
    assert "could not be changed. Tell the user that it was not saved" in seen[1]
    assert "Reading the preferences failed: OperationalError" in caplog.text
    assert "Saving a preference failed: OperationalError" in caplog.text
    assert "John" not in caplog.text + everything_on_disk(assistant) + "".join(seen)


async def test_a_preference_gives_no_right_to_figures(make):  # noqa: F811
    invented = {"kind": "answer", "text": "Saved. Revenue was $7,431."}
    assistant = make(style("table"), invented, invented, invented)
    result = await assistant.send(assistant.start("ceo"), "Always use tables")
    assert result.status == "failed" and "7,431" not in everything_on_disk(assistant)
