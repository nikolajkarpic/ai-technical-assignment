"""The tone through the API."""

import asyncio
import json
import logging

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from assistant.tone import EXAMPLE, MAX_TONE_CHARS
from tests.test_api import assert_plain, serve
from tests.test_api_deletion import waiting  # noqa: F401  (a fixture)
from tests.test_api_history import get
from tests.test_api_runs import Hold, _limit, ask, follow, new_chat  # noqa: F401  (`_limit` is a fixture)
from tests.test_service import HELLO, PRIVATE, broken, make  # noqa: F401  (`make` is a fixture)

TONE = "Warm and direct, like a good colleague."
NOTHING = {"personal": None, "company": None, "can_change_company": True}


def post(client, **body):
    return client.post("/tone/company", json=body)


async def test_change_reset_and_what_a_manager_sees(make, signed, ceo, diesel):
    assistant = make()
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        assert await get(client, "/tone") == NOTHING
        response = await post(client, text=f"  {TONE}\n", user_id="diesel_manager")
        view = response.json()
        assert response.status_code == 200 and view["can_change_company"]
        assert (view["company"]["text"], view["company"]["version"]) == (TONE, 1)
        theirs = (await client.get("/tone", headers=signed(diesel))).json()
        assert theirs == view | {"can_change_company": False}
        response = await post(client, text=None)
        assert (response.status_code, response.json()) == (200, NOTHING)
    versions = assistant._store.list_company_tones()
    assert [version.version for version in versions] == [2, 1]


@pytest.mark.parametrize("user_id", ["diesel_manager", "ceo"])
async def test_without_all_brands_nothing_is_saved(make, signed, diesel, caplog, user_id):
    assistant = make()
    async with serve(assistant) as (_, client):
        client.headers = signed(diesel.model_copy(update={"user_id": user_id}))
        for text in ("Secretive words", PRIVATE, None):
            response = await post(client, text=text, all_brands=True)
            assert response.status_code == 403
            assert response.json() == {
                "message": "Only someone with access to all brands can manage the company-wide tone."
            }
    assert assistant._store.list_company_tones() == []
    assert "Secretive" not in caplog.text and "Smith" not in caplog.text


@pytest.mark.parametrize(
    "text, reason",
    [
        (PRIVATE, "not allowed in a tone"),
        ("Zebra " * MAX_TONE_CHARS, f"{MAX_TONE_CHARS} characters or fewer"),
        ("  ", "Please describe the tone"),
    ],
)
async def test_a_refused_text_gets_its_reason(make, signed, ceo, caplog, text, reason):
    caplog.set_level(logging.DEBUG)
    assistant = make()
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        response = await post(client, text=text)
    assert response.status_code == 422 and reason in response.json()["message"]
    assert not any(secret in response.text + caplog.text for secret in ("Smith", "jane.doe", "555-123", "Zebra"))
    assert assistant._store.list_company_tones() == []


async def test_requests_that_are_not_valid_or_signed_change_nothing(make, signed, ceo, caplog):
    assistant = make()
    async with serve(assistant) as (_, client):
        assert_plain(await client.get("/tone"), 401, caplog)
        assert_plain(await post(client, text=PRIVATE), 401, caplog)
        client.headers = signed(ceo)
        await post(client, text=TONE)
        for body in ({}, {"tone": PRIVATE}, {"text": 1}, {"text": [PRIVATE]}):
            assert_plain(await post(client, **body), 422, caplog)
        assert_plain(await client.post("/tone/company"), 422, caplog)
    assert [version.text for version in assistant._store.list_company_tones()] == [TONE]


async def test_it_cannot_be_read_or_saved(make, signed, ceo, caplog, monkeypatch):
    assistant = make()
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        monkeypatch.setattr(assistant._store, "add_company_tone", broken)
        assert_plain(await post(client, text=TONE), 503, caplog)
        monkeypatch.setattr(assistant._store, "get_tones", broken)
        assert_plain(await client.get("/tone"), 503, caplog)


async def test_a_refusal_of_the_operating_system_is_no_403(make, signed, ceo, caplog, monkeypatch):
    def denied(*args):
        raise PermissionError(13, "Permission denied", "/home/John Smith")

    assistant = make()
    monkeypatch.setattr(assistant._store, "add_company_tone", denied)
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        assert_plain(await post(client, text=TONE), 500, caplog)


async def test_a_change_during_a_run_keeps_it_running(make, signed, ceo):
    assistant = make(HELLO)
    hold = Hold(assistant)
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        chat_id = await new_chat(client, None)
        run_id = await ask(client, None, chat_id)
        await hold.reached.wait()
        assert (await post(client, text=TONE)).status_code == 200
        assert (await get(client, "/status"))["run"] == {"run_id": run_id, "chat_id": chat_id}
        hold.go.set()
        assert (await follow(client, None, run_id))[-1][1]["result"]["status"] == "ok"


async def test_a_waiting_deletion_still_waits(waiting):
    async with waiting() as page:
        page.client.headers = page.headers
        assert (await post(page.client, text=TONE)).status_code == 200
        assert (await page.result())["pending_deletion"] == page.request
        assert (await page.answer("yes"))["message"] == "Deleted 2 reports."


def mine(client, **body):
    return client.post("/tone/personal", json=body)


async def test_a_personal_tone_is_saved_changed_and_removed(make, signed, ceo, diesel):
    assistant = make()
    async with serve(assistant) as (_, client):
        client.headers = signed(diesel)
        response = await mine(client, text=f"  {TONE}\n", user_id="ceo")  # the body cannot name a user
        view = response.json()
        assert response.status_code == 200 and view["personal"]["text"] == TONE
        assert view["company"] is None and not view["can_change_company"]
        assert (await mine(client, text="Short.")).json()["personal"]["text"] == "Short."
        other = await client.get("/tone", headers=signed(ceo))
        assert other.json() == NOTHING and "Short." not in other.text
        response = await mine(client, text=None)
        assert (response.status_code, response.json()) == (200, NOTHING | {"can_change_company": False})


async def test_a_personal_tone_that_is_not_accepted_keeps_the_earlier_one(make, signed, diesel, caplog):
    caplog.set_level(logging.DEBUG)
    assistant = make()
    async with serve(assistant) as (_, client):
        assert_plain(await mine(client, text=PRIVATE), 401, caplog)
        client.headers = signed(diesel)
        await mine(client, text=TONE)
        response = await mine(client, text=PRIVATE)
        assert response.status_code == 422 and "not allowed in a tone" in response.json()["message"]
        assert not any(secret in response.text + caplog.text for secret in ("Smith", "jane.doe", "555-123"))
        assert_plain(await mine(client), 422, caplog)  # an empty body removes nothing
        assert_plain(await client.post("/tone/personal"), 422, caplog)
        assert (await get(client, "/tone"))["personal"]["text"] == TONE


NO_RIGHT = {"message": "Only someone with access to all brands can manage the company-wide tone."}
NO_PREVIEW = {"message": "The preview is not available right now, but you can still save the tone."}


def restore(client, **body):
    return client.post("/tone/company/restore", json=body)


def preview(client, **body):
    return client.post("/tone/preview", json=body)


async def test_the_history_and_a_restore_that_a_manager_sees(make, signed, ceo, diesel, caplog):
    assistant = make()
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        assert await get(client, "/tone/company/versions") == []
        for text in (TONE, "Short.", None):
            await post(client, text=text)
        response = await restore(client, version=1)
        assert response.status_code == 200 and response.json()["company"]["text"] == TONE
        versions = await get(client, "/tone/company/versions")
        assert [(v["version"], v["text"], v["restored_from"], v["live"]) for v in versions] == [
            (4, TONE, 1, True),
            (3, None, None, False),
            (2, "Short.", None, False),
            (1, TONE, None, False),
        ]
        assert (await client.get("/tone", headers=signed(diesel))).json()["company"]["text"] == TONE
        assert (await restore(client, version=3)).json() == NOTHING  # the built-in tone again
        for unknown in (0, 99, 10**30):
            assert_plain(await restore(client, version=unknown), 404, caplog)
        for body in ({}, {"version": "one"}, {"version": 1.5}):
            assert_plain(await restore(client, **body), 422, caplog)
        assert len(await get(client, "/tone/company/versions")) == 5


async def test_an_old_text_that_is_not_accepted_today(make, signed, ceo, caplog):
    assistant = make()
    assistant._store.add_company_tone("ceo", PRIVATE)
    assistant._store.add_company_tone("ceo", TONE)
    async with serve(assistant) as (_, client):
        client.headers = signed(ceo)
        response = await restore(client, version=1)
    assert response.status_code == 422 and "not allowed in a tone" in response.json()["message"]
    assert "Smith" not in response.text + caplog.text
    assert len(assistant._store.list_company_tones()) == 2


@pytest.mark.parametrize("user_id", ["diesel_manager", "ceo"])
async def test_without_all_brands_no_history_and_no_restore(make, signed, diesel, user_id):
    assistant = make()
    assistant._store.add_company_tone("ceo", TONE)
    async with serve(assistant) as (_, client):
        client.headers = signed(diesel.model_copy(update={"user_id": user_id}))
        for response in (
            await client.get("/tone/company/versions"),
            await restore(client, version=1),
            await restore(client, version=99),  # which versions exist is not told either
        ):
            assert (response.status_code, response.json()) == (403, NO_RIGHT)
    assert len(assistant._store.list_company_tones()) == 1


async def test_history_without_identity_or_storage(make, signed, ceo, caplog, monkeypatch):
    assistant = make()
    async with serve(assistant) as (_, client):
        assert_plain(await client.get("/tone/company/versions"), 401, caplog)
        assert_plain(await restore(client, version=1), 401, caplog)
        assert_plain(await preview(client, text=PRIVATE), 401, caplog)
        client.headers = signed(ceo)
        monkeypatch.setattr(assistant._store, "list_company_tones", broken)
        assert_plain(await client.get("/tone/company/versions"), 503, caplog)
        assert_plain(await restore(client, version=1), 503, caplog)


def writer(function):
    """The assistant with this preview model."""

    def use(assistant):
        assistant._preview_model = FunctionModel(function)
        return assistant

    return use


def rewritten(messages, info):
    return ModelResponse(parts=[TextPart(f"Zebra style. {EXAMPLE}")])


async def test_a_preview_saves_nothing_and_logs_no_text(make, signed, diesel, caplog):
    caplog.set_level(logging.DEBUG)
    assistant = writer(rewritten)(make())
    async with serve(assistant) as (_, client):
        client.headers = signed(diesel)
        response = await preview(client, text="Quokka, warm and plain.")
        assert response.status_code == 200
        assert response.json() == {"current": EXAMPLE, "new": f"Zebra style. {EXAMPLE}"}
        response = await preview(client, text=PRIVATE)
        assert response.status_code == 422 and "not allowed in a tone" in response.json()["message"]
        for body in ({}, {"text": None}, {"text": [PRIVATE]}):
            assert_plain(await preview(client, **body), 422, caplog)
        assert await get(client, "/tone") == NOTHING | {"can_change_company": False}
    logged = caplog.text + assistant._settings.trace_path.read_text("utf-8")
    assert not any(text in logged for text in ("Quokka", "Zebra", "Smith"))


async def test_a_preview_that_fails(make, signed, diesel, caplog):
    assistant = writer(lambda messages, info: ModelResponse(parts=[TextPart("No figures.")]))(make())
    async with serve(assistant) as (_, client):
        client.headers = signed(diesel)
        response = await preview(client, text=TONE)
    assert (response.status_code, response.json()) == (503, NO_PREVIEW)


async def test_a_client_that_leaves_stops_the_model_call(make, signed, diesel):
    started, stopped = asyncio.Event(), asyncio.Event()

    async def hang(messages, info):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    assistant = writer(hang)(make())
    async with serve(assistant) as (app, _):
        body = [{"type": "http.request", "body": json.dumps({"text": TONE}).encode()}]
        sent = []

        async def receive():
            if body:
                return body.pop()
            await started.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)

        headers = {"content-type": "application/json", **signed(diesel)}
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "method": "POST",
            "path": "/tone/preview",
            "query_string": b"",
            "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
        }
        async with asyncio.timeout(5):
            await app(scope, receive, send)
        assert stopped.is_set() and sent[0]["status"] == 499
