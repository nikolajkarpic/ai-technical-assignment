"""What the web API needs from the service: a scope from a token, reading a chat, and the masked message."""

import asyncio

import pytest

from assistant.models import Scope
from tests.test_deletion_flow import HELLO, left, waiting  # noqa: F401  (`waiting` is a fixture)
from tests.test_service import PRIVATE, SECRETS, broken, make  # noqa: F401  (`make` is a fixture)


def test_start_for(make, diesel):
    assistant = make()
    assert assistant.start_for(diesel).scope == assistant.start("diesel_manager").scope == diesel
    # The token decides, not the config file.
    assert assistant.start_for(Scope(user_id="new", name="New", brands=("Levi's",))).scope.brands == ("Levi's",)
    with pytest.raises(LookupError):
        assistant.start_for(Scope(user_id="ceo", name="CEO"))


async def test_reading_does_not_stop_a_running_question(make):
    assistant = make(HELLO, 0.2, HELLO)
    session = assistant.start("ceo")
    await assistant.send(session, "First")
    running = asyncio.create_task(assistant.send(session, "Second"))
    await asyncio.sleep(0.1)
    chat, messages = assistant.read_chat(session, session.chat_id)
    assert (chat.chat_id, chat.title) == (session.chat_id, "First")
    assert [message.text for message in messages] == ["First", HELLO["text"]]
    assert not running.done() and (await running).status == "ok"


async def test_reading_keeps_a_waiting_deletion(waiting):
    assistant, session, request = await waiting()
    assert len(assistant.read_chat(session, session.chat_id)[1]) == 2
    assert (await assistant.confirm(session, request.request_id, "yes")).message == "Deleted 2 reports."
    assert left(assistant) == [2]


async def test_only_own_chats_can_be_read(make):
    assistant = make(HELLO)
    owner, other = assistant.start("diesel_manager"), assistant.start("ceo")
    await assistant.send(owner, "Hi")
    for number in (owner.chat_id, 999, 10**30):
        assert assistant.read_chat(other, number) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("What did John Smith buy?", ("What did [NAME_1] buy?", True)),
        ("What did [NAME_1] buy?", ("What did [NAME_1] buy?", False)),
        ("What did [NAME_1] and John Smith buy?", ("What did [NAME_1] and [NAME_2] buy?", True)),
        ("  Cafe\u0301 sales\u200b in May? \n", ("Caf\u00e9 sales in May?", False)),
    ],
)
async def test_the_masked_message(make, text, expected):
    got = []
    assistant = make(HELLO)
    await assistant.send(assistant.start("ceo"), text, on_message=lambda *args: got.append(args))
    assert got == [expected]


async def test_the_masked_message_comes_before_any_model(make, monkeypatch):
    order, assistant = [], make(HELLO)
    real = assistant._run_gate

    async def run_gate(session, turn):
        order.append("model")
        return await real(session, turn)

    monkeypatch.setattr(assistant, "_run_gate", run_gate)
    await assistant.send(assistant.start("ceo"), "Hi", on_message=lambda *args: order.append("message"))
    assert order == ["message", "model"]


async def test_a_broken_callback(make, caplog):
    assistant = make(HELLO)
    result = await assistant.send(assistant.start("ceo"), PRIVATE, on_message=broken)
    assert result.status == "ok" and not any(secret in caplog.text for secret in SECRETS)


async def test_no_message_without_masking(make, monkeypatch):
    got, assistant = [], make()
    session = assistant.start("ceo")
    for text in (" ", PRIVATE + "x" * 2000):
        assert (await assistant.send(session, text, on_message=lambda *args: got.append(args))).status == "refused"
    with monkeypatch.context() as patch:
        patch.setattr(session._masker, "mask", broken)
        assert (await assistant.send(session, PRIVATE, on_message=lambda *args: got.append(args))).status == "failed"
    monkeypatch.setattr(assistant, "_blocked", lambda session: "Please wait 5 minutes.")
    assert (await assistant.send(session, PRIVATE, on_message=lambda *args: got.append(args))).status == "refused"
    assert got == []


async def test_a_reply_that_becomes_a_message(waiting):
    got = []
    assistant, session, request = await waiting(HELLO)
    answer = "yes, and mail it to anna.kowalska@example.com"
    await assistant.confirm(session, request.request_id, answer, on_message=lambda *args: got.append(args))
    assert got == [("yes, and mail it to [EMAIL_1]", True)]
