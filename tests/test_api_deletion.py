"""Deleting reports through the API: only the list shown, only once, and only while it waits."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest

from assistant import api
from assistant.service import CANCELLED_TEXT, NOT_WAITING_TEXT
from tests.test_api import assert_plain, serve
from tests.test_api_runs import Hold, _limit, ask, follow, new_chat  # noqa: F401  (`_limit` is a fixture)
from tests.test_deletion_flow import ASK, DELETE, add, left
from tests.test_service import HELLO, make, stored  # noqa: F401  (`make` is a fixture)


class Page:
    """The CEO's page, with the last question it asked."""

    def __init__(self, assistant, app, client, headers):
        self.assistant, self.app, self.client, self.headers = assistant, app, client, headers

    async def ask(self, text=ASK):
        self.run_id = await ask(self.client, self.headers, self.chat_id, text)
        return await self.result()

    async def result(self):
        return (await follow(self.client, self.headers, self.run_id))[-1][1]["result"]

    async def post(self, request_id, answer, headers=None):
        url = f"/deletions/{request_id}"
        return await self.client.post(url, json={"answer": answer}, headers=headers or self.headers)

    async def answer(self, answer, request_id=None):
        response = await self.post(request_id or self.request["request_id"], answer)
        assert response.status_code == 200, response.text
        return response.json()

    def texts(self):
        return [message.text for message in self.assistant._store.list_messages("ceo", self.chat_id)]


@pytest.fixture
def waiting(make, signed, ceo):
    """A page with a list that waits. All reports but the first, "Returns", are on it."""

    @asynccontextmanager
    async def build(*steps, matches=2):
        assistant = make(DELETE, *steps)
        add(assistant, "Returns")
        for number in range(matches):
            add(assistant, f"Client X {number}")
        async with serve(assistant) as (app, client):
            page = Page(assistant, app, client, signed(ceo))
            page.chat_id = await new_chat(client, page.headers)
            result = await page.ask()
            assert result["status"] == "awaiting_confirmation"
            page.request = result["pending_deletion"]
            assert len(page.request["reports"]) == matches
            yield page

    return build


async def test_confirm_deletes_only_what_was_shown(waiting):
    async with waiting() as page:
        later = add(page.assistant, "Client X, saved later")
        assert (await page.result())["pending_deletion"] == page.request  # a second stream, while it waits
        result = await page.answer("yes")
        assert (result["status"], result["message"]) == ("ok", "Deleted 2 reports.")
        assert left(page.assistant) == [later, 1]
        assert (await page.answer("yes"))["message"] == NOT_WAITING_TEXT
        repeated = await page.result()
        assert repeated["message"] == "Deleted 2 reports." and repeated["pending_deletion"] is None


async def test_two_confirmations_at_the_same_moment(waiting):
    async with waiting() as page:
        results = await asyncio.gather(page.answer("yes"), page.answer("yes"))
        assert {result["message"] for result in results} == {"Deleted 2 reports.", NOT_WAITING_TEXT}
        assert left(page.assistant) == [1] and page.texts().count("Deleted 2 reports.") == 1


async def test_cancel(waiting):
    async with waiting() as page:
        assert (await page.answer("no"))["message"] == CANCELLED_TEXT
        assert (await page.answer("yes"))["message"] == NOT_WAITING_TEXT
        assert (await page.result())["message"] == CANCELLED_TEXT and len(left(page.assistant)) == 3


async def test_a_long_list_needs_its_number(waiting):
    async with waiting(matches=11) as page:
        assert page.request["needs_number"]
        for wrong in ("yes", "12", "1", "011", "999999"):
            result = await page.answer(wrong)
            assert (result["status"], result["pending_deletion"]) == ("awaiting_confirmation", page.request)
        assert len(left(page.assistant)) == 12
        assert (await page.answer("11"))["message"] == "Deleted 11 reports."
        assert left(page.assistant) == [1]


async def test_no_other_answer_reaches_the_core(waiting, caplog):
    async with waiting() as page:
        texts = page.texts()
        numbers = ("2", "1", "12")  # this short list needs none
        for answer in (*numbers, "", " yes", "YES", "yes\n", "y", "2\n", "-2", "1234567", "٢", "²", "John", 2, None):
            assert_plain(await page.post(page.request["request_id"], answer), 422, caplog)
        assert page.texts() == texts and len(left(page.assistant)) == 3
        assert (await page.answer("yes"))["message"] == "Deleted 2 reports."  # it still waited


async def test_old_unknown_and_foreign_requests(waiting, signed, diesel):
    async with waiting(DELETE) as page:
        old, answers = page.request["request_id"], []
        page.request = (await page.ask())["pending_deletion"]
        for number in (old, 0, -1, 999, 10**30):
            for answer in ("yes", "no", "2"):
                answers.append(await page.answer(answer, number) if number else (await page.post(0, answer)).json())
        for number in (page.request["request_id"], 999):
            answers.append((await page.post(number, "yes", signed(diesel))).json())
        for result in answers:
            assert (result["status"], result["message"]) == ("refused", NOT_WAITING_TEXT)
        assert (await page.result())["pending_deletion"] == page.request and len(left(page.assistant)) == 3
        assert (await page.answer("yes"))["message"] == "Deleted 2 reports."


async def test_a_page_that_connects_after_the_end_gets_the_list(make, signed, ceo, monkeypatch):
    monkeypatch.setattr(api, "_UNSEEN_S", 0.2)
    assistant, me = make(DELETE), signed(ceo)
    add(assistant, "Client X")
    async with serve(assistant) as (app, client):
        page = Page(assistant, app, client, me)
        page.chat_id = await new_chat(client, me)
        page.run_id = await ask(client, me, page.chat_id, ASK)
        await app.state.users["ceo"].run.task
        page.request = (await page.result())["pending_deletion"]
        await asyncio.sleep(0.3)
        assert (await page.answer("yes"))["message"] == "Deleted 1 report." and left(assistant) == []


async def test_an_unseen_list_does_not_stop_the_next_question(make, signed, ceo, monkeypatch):
    monkeypatch.setattr(api, "_UNSEEN_S", 0.2)
    assistant, me = make(DELETE, HELLO), signed(ceo)
    add(assistant, "Client X")
    async with serve(assistant) as (app, client):
        page = Page(assistant, app, client, me)
        page.chat_id = await new_chat(client, me)
        await ask(client, me, page.chat_id, ASK)
        await app.state.users["ceo"].run.task
        hold = Hold(assistant)
        page.run_id = await ask(client, me, page.chat_id, "Hi")
        await hold.reached.wait()
        await asyncio.sleep(0.3)
        hold.go.set()
        assert (await page.result())["reply"]["text"] == HELLO["text"] and len(left(assistant)) == 1


async def test_nobody_follows_when_the_list_is_ready(make, signed, ceo, monkeypatch):
    monkeypatch.setattr(api, "_UNSEEN_S", 0.05)
    assistant, me = make(DELETE), signed(ceo)
    report = add(assistant, "Client X")
    async with serve(assistant) as (app, client):
        page = Page(assistant, app, client, me)
        page.chat_id = await new_chat(client, me)
        page.run_id = await ask(client, me, page.chat_id, ASK)
        run = app.state.users["ceo"].run
        await run.task
        while run.session._waiting:
            await asyncio.sleep(0.01)
        assert page.texts()[-1] == CANCELLED_TEXT
        result = await page.result()
        assert (result["status"], result["message"], result["pending_deletion"]) == ("ok", CANCELLED_TEXT, None)
        with assistant._store._connect() as conn:
            [[number]] = conn.execute("SELECT id FROM deletion_requests").fetchall()
        assert (await page.answer("yes", number))["message"] == NOT_WAITING_TEXT
        assert left(assistant) == [report]


@pytest.mark.parametrize("action", ["message", "new chat", "same chat", "other chat"])
async def test_what_cancels_a_list(waiting, action):
    async with waiting(HELLO) as page:
        client, me = page.client, page.headers
        if action == "message":
            first = page.run_id
            assert (await page.ask("yes"))["reply"]["text"] == HELLO["text"]  # typed, so not a confirmation
            assert (await client.get(f"/runs/{first}/events", headers=me)).status_code == 404
        elif action == "new chat":
            await new_chat(client, me)
        else:
            other = page.assistant._store.create_chat(page.app.state.users["ceo"].session.scope).chat_id
            opened = page.chat_id if action == "same chat" else other
            response = await client.post(f"/chats/{opened}/open", headers=me)
            shown = [message["text"] for message in response.json()["messages"]]
            assert shown == (page.texts() if action == "same chat" else [])
        assert page.texts().count(CANCELLED_TEXT) == 1
        if action != "message":
            assert (await page.result())["message"] == CANCELLED_TEXT
        assert (await page.answer("yes"))["message"] == NOT_WAITING_TEXT and len(left(page.assistant)) == 3


async def test_reading_does_not_cancel(waiting):
    async with waiting() as page:
        for path in ("/status", "/chats", "/reports", "/reports/1"):
            assert (await page.client.get(path, headers=page.headers)).status_code == 200
        assert (await page.client.post("/chats/999/open", headers=page.headers)).status_code == 404
        assert (await page.answer("yes"))["message"] == "Deleted 2 reports."


async def test_a_list_from_a_chat_that_is_no_longer_the_current_one(make, signed, ceo):
    """New chat while the question runs, and the page still follows it: the list waits and can be confirmed."""
    assistant, me = make(DELETE, DELETE, HELLO), signed(ceo)
    add(assistant, "Client X")
    hold = Hold(assistant)
    async with serve(assistant) as (app, client):
        page = Page(assistant, app, client, me)
        for confirmed in (False, True):
            hold.reached.clear()
            hold.go.clear()
            page.chat_id = await new_chat(client, me)
            asking = asyncio.create_task(page.ask())
            await hold.reached.wait()
            other = await new_chat(client, me)
            hold.go.set()
            page.request = (await asking)["pending_deletion"]
            session = app.state.users["ceo"].run.session
            assert session.chat_id == page.chat_id and session._waiting
            if confirmed:
                assert (await page.answer("yes"))["message"] == "Deleted 1 report."
            else:  # a message in the other chat cancels it
                await client.post(f"/chats/{other}/messages", json={"text": ""}, headers=me)
                assert session._waiting is None and page.texts()[-1] == CANCELLED_TEXT
                await app.state.users["ceo"].run.task
        assert left(assistant) == []


async def test_a_blocked_user_cannot_confirm(waiting):
    async with waiting() as page:
        page.assistant._store.add_block("ceo", "attacks", datetime.now(UTC) + timedelta(hours=1))
        result = await page.answer("yes")
        assert result["status"] == "refused" and result["message"] != NOT_WAITING_TEXT
        assert len(left(page.assistant)) == 3 and (await page.result())["message"] == result["message"]
        assert (await page.answer("yes"))["message"] == NOT_WAITING_TEXT


async def test_a_saved_note_stays_when_its_list_is_cancelled(make, signed, ceo):  # noqa: F811
    assistant = make(("remember", {"kind": "style_note", "text": "Bold the totals"}), DELETE)
    add(assistant, "Client X")
    async with serve(assistant) as (app, client):
        page = Page(assistant, app, client, signed(ceo))
        page.chat_id = await new_chat(client, page.headers)
        shown = (await page.ask())["offer"]
        assert "Bold the totals" in shown
        await new_chat(client, page.headers)
        result = await page.result()
        assert (result["message"], result["offer"]) == (CANCELLED_TEXT, shown)
