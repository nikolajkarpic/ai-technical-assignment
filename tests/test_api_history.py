"""Earlier chats and saved reports through the API."""

from datetime import UTC, datetime, timedelta

import pytest

from assistant.models import Scope
from tests.test_api import assert_plain, serve
from tests.test_api_runs import Hold, _limit, ask, follow, new_chat  # noqa: F401  (`_limit` is a fixture)
from tests.test_deletion_flow import add
from tests.test_service import HELLO, broken, make  # noqa: F401  (`make` is a fixture)

NUMBERS = (0, -1, 999, 2**63 - 1, 2**63, -(2**63) - 1, 10**30)


async def get(client, path):
    response = await client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


async def open_chat(client, chat_id):
    response = await client.post(f"/chats/{chat_id}/open")
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_chat_from_the_cli_is_listed_opened_and_continued(make, signed, ceo):
    assistant = make(HELLO, HELLO)
    session = assistant.start("ceo")
    await assistant.send(session, "Did John Smith order?")
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        [chat] = await get(client, "/chats")  # the new, empty chat is left out
        assert (chat["chat_id"], chat["title"]) == (session.chat_id, "Did [NAME_1] order?")
        opened = await open_chat(client, session.chat_id)
        messages = opened.pop("messages")
        assert opened == chat and [m["text"] for m in messages] == ["Did [NAME_1] order?", HELLO["text"]]
        assert set(messages[0]) == {"role", "text", "status", "created_at", "answer_id", "rating"}  # no model_history
        run_id = await ask(client, None, session.chat_id, "And in May?")
        assert (await follow(client, None, run_id))[-1][1]["chat_id"] == session.chat_id
        assert len((await open_chat(client, session.chat_id))["messages"]) == 4


async def test_reports(make, signed, ceo):
    assistant = make()
    numbers = [add(assistant, f"Report {number}", "# Text") for number in range(60)]
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        listed = await get(client, "/reports")
        assert [info["report_id"] for info in listed] == numbers[::-1]  # all of them
        assert set(listed[0]) == {"report_id", "title", "created_at", "incomplete"}
        report = await get(client, f"/reports/{numbers[0]}")
        assert (report["title"], report["text"], report["version_of"]) == ("Report 0", "# Text", None)


async def test_only_own_items(make, signed, ceo, diesel, caplog):
    assistant = make(HELLO)
    session = assistant.start("diesel_manager")
    await assistant.send(session, "Hi")
    report = add(assistant, "Diesel", user_id="diesel_manager")
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        assert await get(client, "/chats") == [] == await get(client, "/reports")
        for number in (session.chat_id, *NUMBERS):
            assert_plain(await client.post(f"/chats/{number}/open"), 404, caplog)
            assert_plain(await client.post(f"/chats/{number}/messages", json={"text": "Hi"}), 404, caplog)
        for number in (report, *NUMBERS):
            assert_plain(await client.get(f"/reports/{number}"), 404, caplog)
        client.headers = signed(diesel)
        assert len(await get(client, "/chats")) == len(await get(client, "/reports")) == 1


async def test_reading_during_a_run_keeps_it_running(make, signed, ceo):
    assistant = make(HELLO, HELLO)
    earlier = assistant.start("ceo")
    await assistant.send(earlier, "Hi")
    report = add(assistant, "Returns")
    hold = Hold(assistant)
    async with serve(assistant) as (app, client):
        client.headers = signed(ceo)
        chat_id = await new_chat(client, None)
        run_id = await ask(client, None, chat_id)
        await hold.reached.wait()
        assert len((await open_chat(client, earlier.chat_id))["messages"]) == 2
        assert (await open_chat(client, chat_id))["messages"] == []  # stored when the question ends
        assert len(await get(client, "/chats")) == 1
        assert (await get(client, f"/reports/{report}"))["title"] == "Returns"
        assert (await get(client, "/status"))["run"] == {"run_id": run_id, "chat_id": chat_id}
        hold.go.set()
        assert (await follow(client, None, run_id))[-1][1]["result"]["status"] == "ok"


async def test_a_blocked_user_can_read(make, signed, ceo):
    assistant = make(HELLO)
    session = assistant.start("ceo")
    await assistant.send(session, "Hi")
    report = add(assistant, "Returns")
    assistant._store.add_block("ceo", "attacks", datetime.now(UTC) + timedelta(hours=1))
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        run_id = await ask(client, None, session.chat_id, "Hi")
        assert (await follow(client, None, run_id))[-1][1]["result"]["status"] == "refused"
        assert len(await get(client, "/chats")) == len(await get(client, "/reports")) == 1
        assert len((await open_chat(client, session.chat_id))["messages"]) == 2
        assert (await get(client, f"/reports/{report}"))["title"] == "Returns"


async def test_a_chat_held_with_other_brands(make, signed, diesel):
    assistant = make(HELLO, HELLO)
    old = assistant.start("diesel_manager")
    await assistant.send(old, "Hi")
    async with serve(assistant) as (_, client):
        client.headers = signed(Scope(user_id="diesel_manager", name=diesel.name, brands=("Levi's",)))
        assert len((await open_chat(client, old.chat_id))["messages"]) == 2
        run_id = await ask(client, None, old.chat_id)
        new = (await follow(client, None, run_id))[-1][1]["chat_id"]  # goes on in a new chat
        assert new != old.chat_id and len((await open_chat(client, old.chat_id))["messages"]) == 2


@pytest.mark.parametrize(
    ("method", "path", "broken_call"),
    [
        ("GET", "/chats", "list_chats"),
        ("POST", "/chats/1/open", "get_chat"),
        ("GET", "/reports", "list_reports"),
        ("GET", "/reports/1", "get_report"),
    ],
)
async def test_the_store_fails(make, signed, ceo, caplog, monkeypatch, method, path, broken_call):
    assistant = make()
    monkeypatch.setattr(assistant._store, broken_call, broken)
    async with serve(assistant) as (_, client):
        assert_plain(await client.request(method, path, headers=signed(ceo)), 503, caplog)
