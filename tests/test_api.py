"""The base of the web API: identity, sessions per user, errors, start and shutdown."""

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import Request
from fastapi.routing import iter_route_contexts
from pydantic import SecretStr

from assistant import api
from assistant.identity import SecretError
from assistant.models import Scope
from assistant.service import STOPPED_TEXT, Setup
from tests.conftest import WEB_SECRET
from tests.test_service import HELLO, PRIVATE, SECRETS, broken, make, stored  # noqa: F401  (`make` is a fixture)


@asynccontextmanager
async def serve(assistant, setup=None, extend=None):
    """The started API with a client. `setup`: replaces the setup check, which would call real services."""

    async def nothing_found():
        return Setup()

    assistant.check_setup = setup or nothing_found
    app = api.create_app(assistant._settings.model_copy(update={"web_jwt_secret": WEB_SECRET}), assistant)
    if extend:
        extend(app)
    transport = httpx.ASGITransport(app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://api") as client,
    ):
        yield app, client


def assert_plain(response, code, caplog):
    assert response.status_code == code
    assert response.json() == {"message": api.ERROR_TEXTS.get(code, api.WRONG_TEXT)}
    assert not any(secret in response.text + caplog.text for secret in SECRETS)


def add_test_routes(app):
    """As routes that a later task adds, also directly on the app."""

    @app.get("/broken")
    async def fail():
        raise ValueError(PRIVATE)

    @app.get("/storage")
    async def storage():
        broken()

    @app.post("/body")
    async def body(data: dict[str, int]):
        return data

    @app.get("/raw")
    async def raw(request: Request):
        return len(await request.body())


async def test_every_route_needs_a_valid_token(make, signed, ceo, caplog):
    async with serve(make(), extend=add_test_routes) as (app, client):
        assert (await client.get("/health")).status_code == 200
        routes = list(iter_route_contexts(app.routes))
        paths = {route.path for route in routes}
        assert {"/health", "/status", "/broken"} <= paths and not paths & {"/docs", "/redoc", "/openapi.json"}
        bad = signed(ceo, iss="someone")
        for route in routes:
            if route.path == "/health":
                continue
            path = route.path.replace("{", "").replace("}", "")
            for method in route.methods:
                for headers in ({}, bad, {"Authorization": "Bearer John"}, {"Authorization": "Basic John"}):
                    assert_plain(await client.request(method, path, headers=headers), 401, caplog)
        assert app.state.users == {}


async def test_status_while_and_after_the_setup_check(make, signed, ceo):
    ready = asyncio.Event()

    async def setup():
        await ready.wait()
        return Setup(problems=["No key."], warnings=["No data."])

    async with serve(make(), setup) as (_, client):
        assert (await client.get("/health")).status_code == 200
        empty = {"checked": False, "problems": [], "warnings": [], "run": None}
        assert (await client.get("/status", headers=signed(ceo))).json() == empty
        ready.set()
        await asyncio.sleep(0)
        found = {"checked": True, "problems": ["No key."], "warnings": ["No data."], "run": None}
        assert (await client.get("/status", headers=signed(ceo))).json() == found


async def test_a_failed_setup_check_is_a_problem(make, signed, ceo, caplog):
    async def setup():
        broken()

    async with serve(make(), setup) as (_, client):
        await asyncio.sleep(0)
        assert (await client.get("/status", headers=signed(ceo))).json()["problems"] == [api.SETUP_FAILED_TEXT]
    assert not any(secret in caplog.text for secret in SECRETS)


def ask(assistant, user):
    task = asyncio.create_task(assistant.send(user.session, "How much did we sell?"))
    user.run = api.Run("r1", user.session, task)
    return user.run


async def test_one_session_per_user_until_the_brands_change(make, signed, ceo, diesel):
    assistant = make(5.0, HELLO)
    async with serve(assistant) as (app, client):
        for scope in (ceo, diesel, diesel):
            assert (await client.get("/status", headers=signed(scope))).status_code == 200
        users = app.state.users
        assert set(users) == {"ceo", "diesel_manager"}
        user, first, other = users["diesel_manager"], users["diesel_manager"].session, users["ceo"].session
        run = ask(assistant, user)
        await asyncio.sleep(0.05)
        body = (await client.get("/status", headers=signed(diesel))).json()
        assert body["run"] == {"run_id": "r1", "chat_id": first.chat_id} and user.session is first

        changed = Scope(user_id="diesel_manager", name=diesel.name, brands=("Diesel", "Levi's"))
        await client.get("/status", headers=signed(changed))
        assert user.session is not first and user.session.scope == changed
        assert (await run.task).status == "stopped"
        assert (await client.get("/status", headers=signed(changed))).json()["run"] is None
        assert users["ceo"].session is other


async def test_shutdown_stops_and_records_questions(make, signed, ceo):
    assistant = make(5.0, HELLO)
    async with serve(assistant) as (app, client):
        await client.get("/status", headers=signed(ceo))
        user = app.state.users["ceo"]
        run = ask(assistant, user)
        await asyncio.sleep(0.05)
        user.session = assistant.start_for(ceo)  # a new chat does not stop the question
    assert run.task.done() and run.task.result().status == "stopped"
    assert stored(assistant, run.session)[-1].text == STOPPED_TEXT


async def test_errors_are_plain(make, signed, ceo, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    assistant = make()
    async with serve(assistant, extend=add_test_routes) as (_, client):
        client.headers = signed(ceo)
        with monkeypatch.context() as patch:
            patch.setattr(assistant._store, "create_chat", broken)
            assert_plain(await client.get("/status"), 503, caplog)
        for path in ("/unknown", "/status/", "/docs", "/openapi.json"):
            assert_plain(await client.get(path), 404, caplog)
        assert_plain(await client.post("/status"), 405, caplog)
        assert_plain(await client.get("/broken"), 500, caplog)
        assert_plain(await client.get("/storage"), 503, caplog)
        assert "ValueError" in caplog.text and "OperationalError" in caplog.text
        json_type = {"Content-Type": "application/json"}
        for content in (b'{"John": "Smith"}', b'{"John', b"John \xff", b"[" * 60_000, b""):
            response = await client.post("/body", content=content, headers=json_type)
            assert response.status_code in (400, 422)
            assert_plain(response, response.status_code, caplog)


async def test_the_body_limit(make, signed, ceo, caplog):
    async def chunks(size):
        for _ in range(size // 1024):
            yield b"John" * 256

    async with serve(make(), extend=add_test_routes) as (_, client):
        client.headers = signed(ceo)
        limit = api.MAX_BODY_BYTES
        json_type = {"Content-Type": "application/json"}
        assert (await client.request("GET", "/raw", content=chunks(limit))).json() == limit
        for headers in ({}, {"Content-Length": "5"}):  # none, and a wrong one
            response = await client.request("GET", "/raw", content=chunks(limit + 1024), headers=headers)
            assert_plain(response, 413, caplog)
        assert_plain(await client.post("/body", content=b"John" * limit, headers=json_type), 413, caplog)


@pytest.mark.parametrize("secret", [None, "John" * 7])
def test_no_start_without_a_secret(settings, monkeypatch, capsys, secret):
    changed = settings.model_copy(update={"web_jwt_secret": secret and SecretStr(secret)})
    with pytest.raises(SecretError):
        api.create_app(changed)
    monkeypatch.setattr(api, "load_settings", lambda: changed)
    monkeypatch.setattr(api, "_quiet_logging", lambda settings: None)
    monkeypatch.setattr(api.asyncio, "run", None)  # must not be reached
    assert api.main() == 1
    shown = capsys.readouterr().out
    assert "WEB_JWT_SECRET is missing or shorter" in shown and "John" not in shown


async def test_the_last_traces_are_sent_when_the_api_stops(make):
    assistant, closed = make(), []
    assistant.close = lambda: closed.append(True)
    async with serve(assistant):
        assert closed == []
    assert closed == [True]
