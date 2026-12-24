"""Rating answers through the API."""

import logging

import pytest

from tests.test_api import assert_plain, serve
from tests.test_api_deletion import waiting  # noqa: F401  (a fixture)
from tests.test_api_history import get, open_chat
from tests.test_api_runs import Hold, _limit, ask, follow, new_chat  # noqa: F401  (`_limit` is a fixture)
from tests.test_service import HELLO, PRIVATE, broken, everything_on_disk, make  # noqa: F401  (`make` is a fixture)


async def answered(assistant, user_id="ceo"):
    """The chat and the ID of an answer of this user."""
    session = assistant.start(user_id)
    return session.chat_id, (await assistant.send(session, "Hi")).answer_id


def post(client, answer_id, **body):
    return client.post(f"/answers/{answer_id}/rating", json=body)


async def test_rate_change_and_remove_also_in_a_reopened_chat(make, signed, ceo):
    assistant = make(HELLO)
    chat_id, answer_id = await answered(assistant)
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        bad = {"rating": "bad", "comment": "Too long"}
        steps = [({"rating": "good"}, ("good", "")), (bad, ("bad", "Too long")), ({"rating": None}, None)]
        for body, saved in steps:
            response = await post(client, answer_id, **body)
            assert (response.status_code, response.json()) == (200, {"rating": body["rating"]})
            question, answer = (await open_chat(client, chat_id))["messages"]
            assert (question["answer_id"], question["rating"]) == (None, None)
            assert (answer["answer_id"], answer["rating"]) == (answer_id, body["rating"])
            assert assistant._store.get_rating(answer_id) == saved


async def test_answers_that_cannot_be_rated(make, signed, ceo, caplog):
    """Another executive's, unknown and strange ones, and a question back."""
    assistant = make(HELLO, {"kind": "question", "text": "Which period?"})
    _, foreign = await answered(assistant, "diesel_manager")
    chat_id, none = await answered(assistant)
    assert none is None and assistant._store.list_messages("ceo", chat_id)[-1].text == "Which period?"
    with assistant._store._connect() as conn:
        [[question_back]] = conn.execute("SELECT DISTINCT turn_id FROM messages WHERE chat_id = ?", (chat_id,))
    strange = ("0" * 32, "x" * 20_000, "%00", "%FF", "%F0%9F%98%80", "'%20OR%201=1--", "..%2F..%2Fchats", "%0A", "-1")
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        for answer_id in (foreign, question_back, *strange):
            for rating in ("good", None):
                assert_plain(await post(client, answer_id, rating=rating, comment=PRIVATE), 404, caplog)
    assert assistant._store.count_ratings() == {"good": 0, "bad": 0}


async def test_requests_that_are_not_valid_change_nothing(make, signed, ceo, caplog):
    assistant = make(HELLO)
    _, answer_id = await answered(assistant)
    async with serve(assistant) as (_, client):
        assert_plain(await post(client, answer_id, rating="good", comment=PRIVATE), 401, caplog)
        client.headers = signed(ceo)
        limit = "\U0001f600" * 1000  # characters, not bytes
        assert (await post(client, answer_id, rating="good", comment=limit)).status_code == 200
        bodies = [{}, {"comment": PRIVATE}, {"rating": "John Smith"}, {"rating": ""}, {"rating": 1}, {"rating": "GOOD"}]
        bodies += [{"rating": rating, "comment": PRIVATE + "x" * 1000} for rating in ("bad", None)]
        bodies += [{"rating": "bad", "comment": limit + "x"}, {"rating": "bad", "comment": ["John"]}]
        for body in bodies:
            assert_plain(await post(client, answer_id, **body), 422, caplog)
        assert_plain(await client.post(f"/answers/{answer_id}/rating"), 422, caplog)
    assert assistant._store.get_rating(answer_id) == ("good", limit)


@pytest.mark.parametrize("rating", ["bad", None])
async def test_it_cannot_be_stored(make, signed, ceo, caplog, monkeypatch, rating):
    assistant = make(HELLO)
    _, answer_id = await answered(assistant)
    monkeypatch.setattr(assistant._store, "rate", broken)
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        assert_plain(await post(client, answer_id, rating=rating, comment=PRIVATE), 503, caplog)


async def test_the_comment_is_not_logged_or_returned(make, signed, ceo, caplog):
    caplog.set_level(logging.DEBUG)
    assistant = make(HELLO)
    _, answer_id = await answered(assistant)
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        response = await post(client, answer_id, rating="bad", comment=f"Zebra. {PRIVATE}")
        assert response.json() == {"rating": "bad"}
    assert "Zebra" in assistant._store.get_rating(answer_id)[1] and "Zebra" not in caplog.text
    assert not any(secret in caplog.text + everything_on_disk(assistant) for secret in ("Smith", "jane.doe", "555-123"))


async def test_rating_during_a_run_keeps_it_running(make, signed, ceo):
    assistant = make(HELLO, HELLO)
    _, answer_id = await answered(assistant)
    hold = Hold(assistant)
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        chat_id = await new_chat(client, None)
        run_id = await ask(client, None, chat_id)
        await hold.reached.wait()
        assert (await post(client, answer_id, rating="good")).status_code == 200
        assert (await get(client, "/status"))["run"] == {"run_id": run_id, "chat_id": chat_id}
        hold.go.set()
        result = (await follow(client, None, run_id))[-1][1]["result"]
        assert result["status"] == "ok" and result["answer_id"] not in (None, answer_id)
        assert (await post(client, result["answer_id"], rating="bad")).status_code == 200


async def test_a_waiting_deletion_still_waits(waiting):
    async with waiting() as page:
        # An answer in another chat. Stored directly, because a new question would cancel the list.
        store, scope = page.assistant._store, page.app.state.users["ceo"].session.scope
        store.add_message("ceo", store.create_chat(scope).chat_id, "t1", "assistant", "Hi", "ok", can_rate=True)
        page.client.headers = page.headers
        for rating in ("good", None):
            assert (await post(page.client, "t1", rating=rating)).status_code == 200
        assert (await page.result())["pending_deletion"] == page.request
        assert (await page.answer("yes"))["message"] == "Deleted 2 reports."
