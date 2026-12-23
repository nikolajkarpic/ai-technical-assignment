"""Questions as background runs: asking, following, stopping, and one at a time per user."""

import asyncio
import gc
import json
import logging
import tempfile
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn

from assistant import api
from assistant.service import BUSY_TEXT, CANCELLED_TEXT, FAILURE_TEXTS, STOPPED_TEXT
from tests.test_api import assert_plain, serve
from tests.test_deletion_flow import ASK, DELETE, add, left
from tests.test_service import HELLO, PRIVATE, SECRETS, broken, make, stored  # noqa: F401  (a fixture)

ANSWER = {"kind": "answer", "text": "You are welcome."}
CHECKING = ("progress", {"text": "Checking your question"})


@pytest.fixture(autouse=True)
async def _limit():
    """A run that never ends must fail the test and not hang it."""
    async with asyncio.timeout(20):
        yield


class Hold:
    """Holds every question after the safety check, until `go` is set."""

    def __init__(self, assistant):
        self.reached, self.go = asyncio.Event(), asyncio.Event()
        connect = assistant._connect

        async def held():
            self.reached.set()
            await self.go.wait()
            return await connect()

        assistant._connect = held


@asynccontextmanager
async def serve_live(assistant):
    """Over a real server, because httpx.ASGITransport returns a stream only when it has ended.

    On a Unix socket, which the network guard allows.
    """
    async with serve(assistant) as (app, _):
        with tempfile.TemporaryDirectory() as folder:
            path = f"{folder}/api"
            server = uvicorn.Server(uvicorn.Config(app, uds=path, lifespan="off", log_config=None))
            task = asyncio.create_task(server.serve())
            while not server.started:
                await asyncio.sleep(0.01)
            transport = httpx.AsyncHTTPTransport(uds=path)
            try:
                async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
                    yield app, client
            finally:
                server.should_exit = True
                await task


async def new_chat(client, headers):
    response = await client.post("/chats", headers=headers)
    assert response.status_code == 200
    return response.json()["chat_id"]


async def ask(client, headers, chat_id, text="How much did we sell?"):
    response = await client.post(f"/chats/{chat_id}/messages", json={"text": text}, headers=headers)
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


async def read(lines, until=None):
    """The events as (name, data), up to the first one called `until`, or to the end."""
    found, name = [], None
    async for line in lines:
        key, _, value = line.partition(": ")
        if key == "event":
            name = value
        elif key == "data":
            found.append((name, json.loads(value)))
            if name == until:
                break
    return found


async def follow(client, headers, run_id):
    async with client.stream("GET", f"/runs/{run_id}/events", headers=headers) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        return await read(response.aiter_lines())


async def stop(client, headers, run_id):
    response = await client.post(f"/runs/{run_id}/stop", headers=headers)
    assert response.status_code == 200
    return response.json()["stopped"]


async def test_ask_and_follow(make, signed, ceo):
    assistant, me = make(HELLO), signed(ceo)
    async with serve(assistant) as (app, client):
        chat_id = await new_chat(client, me)
        run_id = await ask(client, me, chat_id, "How much did we sell?")
        events = await follow(client, me, run_id)
        assert events[:2] == [("message", {"text": "How much did we sell?", "hidden": False}), CHECKING]
        [(name, data)] = events[2:]
        assert name == "result" and data["chat_id"] == chat_id
        assert data["result"]["status"] == "ok" and data["result"]["reply"]["text"] == HELLO["text"]
        assert await follow(client, me, run_id) == events  # opened after the end
        assert app.state.users["ceo"].run.followers == 0
        assert (await client.get("/status", headers=me)).json()["run"] is None


async def test_one_question_at_a_time(make, signed, ceo, diesel):
    assistant, me, other = make(HELLO, HELLO, HELLO), signed(ceo), signed(diesel)
    hold = Hold(assistant)
    async with serve(assistant) as (_, client):
        first = await new_chat(client, me)

        def post(chat_id):
            return client.post(f"/chats/{chat_id}/messages", json={"text": "Hi"}, headers=me)

        responses = await asyncio.gather(post(first), post(first))
        accepted, refused = sorted(responses, key=lambda response: response.status_code)
        assert (accepted.status_code, refused.status_code) == (202, 409)
        assert refused.json() == {"message": BUSY_TEXT, **accepted.json()}

        second = await new_chat(client, me)
        for chat_id in (second, 999):
            response = await post(chat_id)
            assert (response.status_code, response.json()) == (409, refused.json())
        theirs = await ask(client, other, await new_chat(client, other))
        hold.go.set()
        for headers, run_id in ((me, accepted.json()["run_id"]), (other, theirs)):
            assert (await follow(client, headers, run_id))[-1][1]["result"]["status"] == "ok"
        assert (await post(second)).status_code == 202


async def test_a_closed_stream_does_not_stop_the_run(make, signed, ceo):
    assistant, me = make(HELLO), signed(ceo)
    hold = Hold(assistant)
    async with serve_live(assistant) as (app, client):
        run_id = await ask(client, me, await new_chat(client, me))
        run = app.state.users["ceo"].run
        url = f"/runs/{run_id}/events"
        async with client.stream("GET", url, headers=me) as staying:
            lines = staying.aiter_lines()
            before = await read(lines, until="progress")
            async with client.stream("GET", url, headers=me) as leaving:
                assert await read(leaving.aiter_lines(), until="progress") == before
                assert run.followers == 2
            while run.followers == 2:
                await asyncio.sleep(0.01)
            assert run.followers == 1 and not run.task.done()
            hold.go.set()
            [(name, data)] = await read(lines)  # live
        assert name == "result" and data["result"]["status"] == "ok"
        assert await follow(client, me, run_id) == [*before, (name, data)]
        assert [message.text for message in stored(assistant, run.session)][1] == HELLO["text"]
        while run.followers:
            await asyncio.sleep(0.01)


async def test_nobody_follows(make, signed, ceo):
    assistant, me = make(HELLO), signed(ceo)
    async with serve(assistant) as (app, client):
        await ask(client, me, await new_chat(client, me))
        run = app.state.users["ceo"].run
        await run.task
        assert [message.text for message in stored(assistant, run.session)][1] == HELLO["text"]


async def test_stop_and_ask_again(make, signed, ceo):
    assistant, me = make(ANSWER), signed(ceo)
    hold = Hold(assistant)
    async with serve(assistant) as (_, client):
        chat_id = await new_chat(client, me)
        run_id = await ask(client, me, chat_id)
        await hold.reached.wait()
        assert await stop(client, me, run_id)
        events = await follow(client, me, run_id)
        assert [name for name, _ in events] == ["message", "progress", "result"]
        assert events[-1][1]["result"]["status"] == "stopped"
        hold.go.set()
        again = await ask(client, me, chat_id)  # at once
        events = await follow(client, me, again)
        assert events[-1][1]["result"]["reply"]["text"] == ANSWER["text"]
        assert not await stop(client, me, again)
        assert await follow(client, me, again) == events
        response = await client.post(f"/runs/{run_id}/stop", headers=me)  # only the last run is kept
        assert response.status_code == 404


async def test_stop_just_as_the_answer_arrives(make, signed, ceo):
    """Whoever is first wins, and the result says the same as the reply to Stop."""
    assistant, me = make(*[HELLO] * 20), signed(ceo)
    hold = Hold(assistant)
    async with serve(assistant) as (_, client):
        chat_id = await new_chat(client, me)
        for turns in range(40, 200, 8):  # of the event loop before Stop. The answer takes about 80 to 160
            hold.reached.clear()
            hold.go.clear()
            run_id = await ask(client, me, chat_id)
            await hold.reached.wait()
            hold.go.set()
            for _ in range(turns):
                await asyncio.sleep(0)
            stopped = await stop(client, me, run_id)
            results = [data["result"] for name, data in await follow(client, me, run_id) if name == "result"]
            assert [result["status"] for result in results] == ["stopped" if stopped else "ok"]


async def test_stop_after_the_end_keeps_a_deletion_list(make, signed, ceo):
    assistant, me = make(DELETE, HELLO), signed(ceo)
    add(assistant, "Client X")
    async with serve(assistant) as (app, client):
        chat_id = await new_chat(client, me)
        run_id = await ask(client, me, chat_id, ASK)
        result = (await follow(client, me, run_id))[-1][1]["result"]
        assert result["status"] == "awaiting_confirmation"
        session = app.state.users["ceo"].session
        assert not await stop(client, me, run_id) and session._waiting

        await new_chat(client, me)
        assert session._waiting is None and stored(assistant, session)[-1].text == CANCELLED_TEXT
        assert len(left(assistant)) == 1


async def test_a_list_of_another_chat_is_cancelled_by_a_message(make, signed, ceo):
    assistant, me = make(DELETE, HELLO), signed(ceo)
    add(assistant, "Client X")
    hold = Hold(assistant)
    async with serve(assistant) as (app, client):
        await ask(client, me, await new_chat(client, me), ASK)
        run = app.state.users["ceo"].run
        await hold.reached.wait()
        other = await new_chat(client, me)
        hold.go.set()
        await run.task
        assert run.session._waiting
        await follow(client, me, await ask(client, me, other))
        assert run.session._waiting is None and stored(assistant, run.session)[-1].text == CANCELLED_TEXT


async def test_new_chat_during_a_run_and_back(make, signed, ceo):
    assistant, me = make(HELLO, ANSWER), signed(ceo)
    hold = Hold(assistant)
    async with serve(assistant) as (_, client):
        first = await new_chat(client, me)
        run_id = await ask(client, me, first)
        await hold.reached.wait()
        assert await new_chat(client, me) != first
        assert (await client.get("/status", headers=me)).json()["run"] == {"run_id": run_id, "chat_id": first}
        hold.go.set()
        data = (await follow(client, me, run_id))[-1][1]
        assert (data["chat_id"], data["result"]["status"]) == (first, "ok")

        data = (await follow(client, me, await ask(client, me, first, "And in May?")))[-1][1]
        assert data["chat_id"] == first and data["result"]["reply"]["text"] == ANSWER["text"]
        texts = [message.text for message in assistant._store.list_messages("ceo", first)]
        assert texts == ["How much did we sell?", HELLO["text"], "And in May?", ANSWER["text"]]


async def test_only_own_chats_and_runs(make, signed, ceo, diesel, caplog):
    assistant, me, other = make(HELLO), signed(ceo), signed(diesel)
    hold = Hold(assistant)
    async with serve(assistant) as (app, client):
        chat_id = await new_chat(client, me)
        run_id = await ask(client, me, chat_id)
        await hold.reached.wait()
        for run in (run_id, "unknown"):
            assert_plain(await client.get(f"/runs/{run}/events", headers=other), 404, caplog)
            assert_plain(await client.post(f"/runs/{run}/stop", headers=other), 404, caplog)
        for number in (chat_id, 999, 10**30):
            response = await client.post(f"/chats/{number}/messages", json={"text": "Hi"}, headers=other)
            assert_plain(response, 404, caplog)
        assert app.state.users["diesel_manager"].run is None
        hold.go.set()
        assert (await follow(client, me, run_id))[-1][1]["result"]["status"] == "ok"


async def test_private_data_is_in_no_event_and_not_kept(make, signed, ceo, caplog):
    caplog.set_level(logging.DEBUG)
    assistant, me = make(HELLO), signed(ceo)
    hold = Hold(assistant)
    async with serve(assistant) as (app, client):
        run_id = await ask(client, me, await new_chat(client, me), PRIVATE)
        await hold.reached.wait()
        run = app.state.users["ceo"].run
        gc.collect()
        frames, coroutine = [], run.task.get_coro()
        while coroutine is not None and hasattr(coroutine, "cr_frame"):
            frames.append(coroutine.cr_frame.f_locals)
            coroutine = coroutine.cr_await
        assert len(frames) >= 2  # Run.answer and Assistant.send
        kept = repr(frames) + repr(run) + caplog.text
        hold.go.set()
        events = await follow(client, me, run_id)
    assert events[0][1]["hidden"] and "[NAME_1]" in events[0][1]["text"]
    assert not any(secret in json.dumps(events) + kept + caplog.text for secret in SECRETS)


async def test_the_core_checks_the_text(make, signed, ceo, caplog):
    assistant, me = make(), signed(ceo)
    async with serve(assistant) as (_, client):
        chat_id = await new_chat(client, me)
        for text in ("", "x" * 2001):
            [(name, data)] = await follow(client, me, await ask(client, me, chat_id, text))
            assert (name, data["result"]["status"]) == ("result", "refused")
        for body in ({}, {"text": None}, {"text": ["John"]}):
            response = await client.post(f"/chats/{chat_id}/messages", json=body, headers=me)
            assert_plain(response, 422, caplog)


async def test_an_unexpected_error(make, signed, ceo, caplog, monkeypatch):
    assistant, me = make(HELLO, HELLO), signed(ceo)
    async with serve(assistant) as (_, client):
        chat_id = await new_chat(client, me)
        with monkeypatch.context() as patch:
            patch.setattr(assistant, "_finish", broken)
            events = await follow(client, me, await ask(client, me, chat_id, PRIVATE))
        assert [name for name, _ in events] == ["message", "progress", "result"]
        result = events[-1][1]["result"]
        assert result["status"] == "failed" and len(result["code"]) == 6 and result["code"] in caplog.text
        assert result["message"] == f"{FAILURE_TEXTS['internal_error']} (Code: {result['code']})"
        assert not any(secret in json.dumps(events) + caplog.text for secret in SECRETS)
        events = await follow(client, me, await ask(client, me, chat_id))
        assert events[-1][1]["result"]["status"] == "ok"


async def test_shutdown_ends_a_run(make, signed, ceo):
    assistant, me = make(), signed(ceo)
    hold = Hold(assistant)
    async with serve(assistant) as (app, client):
        await ask(client, me, await new_chat(client, me))
        await hold.reached.wait()
        run = app.state.users["ceo"].run
    assert run.task.done() and run.events[-1].data["result"].status == "stopped"
    assert stored(assistant, run.session)[-1].text == STOPPED_TEXT


async def test_a_cancelled_task_still_gives_a_result(make, signed, ceo):
    """As asyncio does with tasks that are left when the program ends."""
    assistant, me = make(), signed(ceo)
    hold = Hold(assistant)
    async with serve(assistant) as (app, client):
        await ask(client, me, await new_chat(client, me))
        await hold.reached.wait()
        run = app.state.users["ceo"].run
        run.task.cancel()
        await asyncio.wait([run.task])
        assert [event.event for event in run.events] == ["message", "progress", "result"]
        assert run.events[-1].data["result"].status == "stopped"
        assert stored(assistant, run.session)[-1].text == STOPPED_TEXT
