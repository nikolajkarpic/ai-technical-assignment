"""The offer to always use a style, after three requests for it. Made once ever for each user and kind."""

import logging

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from assistant.models import Preferences
from assistant.service import OFFER_TEXTS
from assistant.storage.store import Store
from tests.test_preferences import DONE, style
from tests.test_safety_flow import allowed
from tests.test_safety_flow import make as make_checked  # noqa: F401 (fixture)
from tests.test_service import (  # noqa: F401 (make is a fixture)
    HELLO,
    QUERY,
    REPORT,
    broken,
    frame,
    make,
    no_waits,
    reports,
    stored,
    traces,
)

TABLES, SHORT = OFFER_TEXTS["table"], OFFER_TEXTS["short"]
QUESTION = {"kind": "question", "text": "Which period?"}
DECLINED = {"kind": "declined", "text": "I cannot see costs."}


def once(value, kind="format"):
    return style(value, kind, lasting=False)


def earlier(assistant, value="table", kind="format", times=2, user_id="ceo"):
    """Requests from earlier messages."""
    for number in range(times):
        assistant._store.count_style_request(user_id, f"{user_id} {value} {number}", kind, value)


async def ask(assistant, user_id="ceo"):
    """The offer after a message in a new chat."""
    return (await assistant.send(assistant.start(user_id), "Revenue as a table")).offer


async def test_offered_once_after_three_requests_in_different_chats(make):  # noqa: F811
    assistant = make(*[once("table"), DONE] * 6)
    # Ignored, and three times more.
    assert [await ask(assistant) for _ in range(6)] == [None, None, TABLES, None, None, None]
    assert assistant._store.get_preferences("ceo") == Preferences()


async def test_shown_below_the_answer_and_in_the_stored_chat_only(make):  # noqa: F811
    assistant = make(once("table"), DONE)
    earlier(assistant)
    session = assistant.start("ceo")
    result = await assistant.send(session, "Revenue as a table")
    assert (result.offer, result.reply.text) == (TABLES, "Done.")
    assert stored(assistant, session)[-1].text == f"Done.\n\n{TABLES}"
    assert traces(assistant)[-1].reply == "Done."


async def test_one_message_counts_once_with_its_last_value(make):  # noqa: F811
    assistant = make([once("table"), once("table"), once("table")], DONE, [once("table"), once("bullets")], DONE)
    assert await ask(assistant) is None
    earlier(assistant, "bullets")
    assert await ask(assistant) == OFFER_TEXTS["bullets"]


async def test_different_values_do_not_count_together(make):  # noqa: F811
    assistant = make(once("table"), DONE)
    earlier(assistant, "bullets")
    assert await ask(assistant) is None


async def test_requests_of_another_user_do_not_count(make):  # noqa: F811
    assistant = make(once("table"), DONE, once("table"), DONE)
    earlier(assistant, user_id="diesel_manager")
    assert await ask(assistant) is None
    assert await ask(assistant, "diesel_manager") == TABLES


async def test_requests_equal_to_the_saved_preference_do_not_count(make):  # noqa: F811
    assistant = make(*[once("table"), DONE] * 3, once("bullets"), DONE)
    assistant._store.set_preference("ceo", "format", "table")
    assert [await ask(assistant) for _ in range(3)] == [None] * 3
    earlier(assistant, "bullets")
    assert await ask(assistant) == OFFER_TEXTS["bullets"]


@pytest.mark.parametrize("last", [style("table"), style("text"), style("reset")])
async def test_no_offer_for_a_kind_that_was_just_saved_or_reset(make, last):  # noqa: F811
    assistant = make([once("table"), last], DONE)
    earlier(assistant)
    assert await ask(assistant) is None


@pytest.mark.parametrize(
    "reply", [QUESTION, DECLINED, {**DONE, "missing": "October"}], ids=["question", "declined", "incomplete"]
)
async def test_the_offer_waits_for_a_complete_answer(make, reply):  # noqa: F811
    assistant = make(once("table"), reply, once("table"), DONE)
    earlier(assistant)
    assert await ask(assistant) is None
    assert await ask(assistant) == TABLES


async def test_one_offer_for_each_kind_and_one_at_a_time(make):  # noqa: F811
    both = [once("table"), once("short", "depth")]
    assistant = make(both, DONE, both, DONE, both, DONE)
    earlier(assistant)
    earlier(assistant, "short", "depth")
    assert [await ask(assistant) for _ in range(3)] == [TABLES, SHORT, None]


async def test_a_reset_does_not_bring_the_offer_back(make):  # noqa: F811
    assistant = make(once("table"), DONE, style("table"), DONE, style("reset"), DONE, once("table"), DONE)
    earlier(assistant)
    assert [await ask(assistant) for _ in range(4)] == [TABLES, None, None, None]


def test_two_sessions_at_once_make_one_offer(settings):
    first, second = Store(settings.database_path), Store(settings.database_path)
    for number in range(3):
        first.count_style_request("a", str(number), "format", "table")
    assert [store.add_offer("a", "format", "table", 3) for store in (first, second)] == [True, False]
    assert not first.add_offer("a", "format", "bullets", 0)


async def test_yes_reaches_both_models_with_the_offer_and_is_saved(make_checked, fake_runner):  # noqa: F811
    gate_seen, seen = [], []
    assistant = make_checked(
        [allowed("Revenue as a table"), allowed("Always use tables")],
        [once("table"), QUERY, DONE, style("table"), DONE],
        gate_seen=gate_seen,
        seen=seen,
    )
    fake_runner.results = [frame()]
    earlier(assistant)
    session = assistant.start("ceo")
    assert (await assistant.send(session, "Revenue as a table")).offer == TABLES
    assert (await assistant.send(session, "yes")).offer is None
    assert TABLES in gate_seen[1]
    assert TABLES in seen[3] and "call set_preference with lasting true" in seen[3]
    assert assistant._store.get_preferences("ceo") == Preferences(format="table")


async def test_the_agent_sees_the_offer_after_an_answer_in_plain_text(make):  # noqa: F811
    assistant = make(once("table"))
    scripted, texts = assistant._main_model, []

    def model(messages, info):
        texts.append([part.content for m in messages for part in m.parts if isinstance(part, TextPart)])
        return ModelResponse(parts=[TextPart("Done.")])

    async def first_scripted(messages, info):
        return model(messages, info) if len(messages) > 1 else await scripted.function(messages, info)

    assistant._main_model = FunctionModel(first_scripted)
    earlier(assistant)
    session = assistant.start("ceo")
    assert (await assistant.send(session, "Revenue as a table")).offer == TABLES
    await assistant.send(session, "Hi")
    assert ["Done.", TABLES] in texts


async def test_the_offer_is_not_in_a_saved_report(make, fake_runner):  # noqa: F811
    seen = []
    assistant = make(once("table"), QUERY, REPORT, HELLO, seen=seen)
    fake_runner.results = [frame()]
    earlier(assistant)
    session = assistant.start("ceo")
    result = await assistant.send(session, "Create a report on returns, as a table")
    assert result.offer == TABLES
    [report] = reports(assistant, session)
    assert assistant.open_report(session, report.report_id).text == REPORT["text"]
    await assistant.send(session, "Hi")
    assert f"saved as report number {report.report_id}. Below the reply" in seen[-1] and TABLES in seen[-1]


@pytest.mark.parametrize("method", ["count_style_request", "add_offer"])
async def test_a_failing_store_costs_only_the_offer(make, monkeypatch, caplog, method):  # noqa: F811
    assistant = make(once("table"), DONE, once("table"), DONE)
    earlier(assistant)
    with monkeypatch.context() as patch, caplog.at_level(logging.INFO):
        patch.setattr(assistant._store, method, broken)
        result = await assistant.send(assistant.start("ceo"), "Revenue as a table")
    assert (result.status, result.reply.text, result.offer) == ("ok", "Done.", None)
    assert "OperationalError" in caplog.text and "John" not in caplog.text
    assert await ask(assistant) == TABLES


async def test_unreadable_preferences_count_nothing(make, monkeypatch):  # noqa: F811
    assistant = make(once("table"), DONE)
    earlier(assistant)
    monkeypatch.setattr(assistant._store, "get_preferences", broken)
    assert await ask(assistant) is None


async def test_a_recorded_offer_is_shown_even_if_the_chat_cannot_be_stored(make, monkeypatch):  # noqa: F811
    assistant = make(once("table"), DONE)
    earlier(assistant)
    monkeypatch.setattr(assistant._store, "add_message", broken)
    assert await ask(assistant) == TABLES


def test_every_style_has_its_sentence():
    assert set(OFFER_TEXTS) == {"table", "bullets", "text", "short", "standard", "detailed"}


async def test_the_standard_depth_is_not_offered_while_nothing_is_saved(make):  # noqa: F811
    assistant = make(once("standard", "depth"), DONE, once("standard", "depth"), DONE)
    earlier(assistant, "standard", "depth")
    assert await ask(assistant) is None
    assistant._store.set_preference("ceo", "depth", "short")
    assert await ask(assistant) == OFFER_TEXTS["standard"]
