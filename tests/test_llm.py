import asyncio
import logging
from types import SimpleNamespace

import anthropic
import pytest
from google.genai import errors as google_errors
from pydantic_ai import Agent
from pydantic_ai.exceptions import (
    FallbackExceptionGroup,
    ModelAuthenticationError,
    ModelHTTPError,
    ModelRateLimitError,
    ModelRequestRejectedError,
    ModelRequestTimeout,
    ModelUnavailableError,
    UnexpectedModelBehavior,
)
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage

from assistant.config import Settings
from assistant.llm import models as llm
from assistant.models import FailureReason

KEYS = {"gemini_api_key": "gem-SECRET-1", "anthropic_api_key": "ant-SECRET-2"}


def _settings(**keys):
    return Settings(_env_file=None, **keys)


def _down(name="m"):
    return ModelUnavailableError(name, "busy")


def _wrong_key(name="m"):
    return ModelAuthenticationError(name, "bad")


def _model(name, *steps, calls=None):
    """Plays `steps` (text or exception); the last one repeats."""
    steps = list(steps)

    async def play(messages, info):
        if calls is not None:
            calls.append(name)
        step = steps.pop(0) if len(steps) > 1 else steps[0]
        if isinstance(step, float):
            await asyncio.sleep(step)
            step = "late"
        if isinstance(step, BaseException):
            raise step
        return ModelResponse(parts=[TextPart(step)])

    return FunctionModel(play, model_name=name)


def _ask(chain):
    return asyncio.run(Agent(chain).run("hi"))


def _chain(*models, timeout_s=5):
    return llm._chain(list(models), timeout_s, retry_delay_s=0)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(llm, "_clock", lambda: now[0])
    llm._breakers.clear()
    yield now
    llm._breakers.clear()


@pytest.mark.parametrize(
    "keys, expected",
    [
        (KEYS, Settings.model_fields["main_models"].default),
        ({"gemini_api_key": "k"}, ["gemini-helium", "gemini-4-hydrogen", "gemini-3.5-flash-lite"]),
        ({"anthropic_api_key": "k"}, ["claude-sonnet-5-6", "claude-haiku-5-5"]),
        ({}, []),
    ],
)
def test_usable_models_keep_the_order(keys, expected):
    names = Settings.model_fields["main_models"].default
    assert llm.usable_models(names, _settings(**keys)) == expected


def test_unknown_prefix():
    with pytest.raises(ValueError, match="claude.*gemini"):
        llm.usable_models(["gpt-9"], _settings(**KEYS))


def test_build_model_with_only_gemini_and_without_keys():
    settings = _settings(gemini_api_key="gem-SECRET-1")
    chain = llm.build_model(settings.main_models, settings, request_timeout_s=12)
    assert [m.model_name for m in chain.models] == ["gemini-helium", "gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    assert chain.models[0].wrapped.settings == {"timeout": 12.0, "max_retries": 0}
    with pytest.raises(llm.NoModelAvailable, match="ANTHROPIC_API_KEY or GEMINI_API_KEY in the .env"):
        llm.build_model(settings.main_models, _settings(), 30)


def test_keys_are_not_in_repr():
    settings = _settings(**KEYS)
    chain = llm.build_model(settings.main_models, settings, 30)
    text = repr(chain) + "".join(repr(m.wrapped) + repr(m.wrapped.client) + repr(m.wrapped.provider) for m in chain.models)
    assert "SECRET" not in text


def test_retry_then_success():
    calls = []
    result = _ask(_chain(_model("a", _down(), "ok", calls=calls), _model("b", "no", calls=calls)))
    assert (result.output, calls, result.response.model_name) == ("ok", ["a", "a"], "a")
    assert [(a.model_name, a.kind, a.error) for a in result.response.failed_attempts] == [
        ("a", "retry", "ModelUnavailableError")
    ]


def test_one_retry_then_the_next_model():
    calls = []
    result = _ask(_chain(_model("a", _down(), calls=calls), _model("b", "ok", calls=calls)))
    assert (result.output, calls, result.response.model_name) == ("ok", ["a", "a", "b"], "b")
    assert [(a.model_name, a.kind) for a in result.response.failed_attempts] == [("a", "retry"), ("a", "fallback")]


@pytest.mark.parametrize(
    "error", [ModelRateLimitError("a", "slow down", retry_after=30), _wrong_key("a")], ids=["long wait", "key"]
)
def test_no_retry_when_waiting_is_no_help(error):
    calls = []
    assert _ask(_chain(_model("a", error, calls=calls), _model("b", "ok", calls=calls))).output == "ok"
    assert calls == ["a", "b"]


def test_wrong_key_is_logged_without_key_or_body(caplog):
    error = ModelHTTPError.for_category(ModelAuthenticationError, status_code=401, model_name="a", body="gem-SECRET-1")
    with caplog.at_level(logging.DEBUG):
        assert _ask(_chain(_model("a", error), _model("b", "ok"))).output == "ok"
    assert "ModelAuthenticationError" in caplog.text and "SECRET" not in caplog.text


def test_timeout_moves_on():
    calls = []
    result = _ask(_chain(_model("a", 30.0, calls=calls), _model("b", "ok", calls=calls), timeout_s=0.05))
    assert (result.output, calls) == ("ok", ["a", "b"])
    assert ModelRequestTimeout.__name__ in result.response.failed_attempts[0].error


def test_a_hanging_model_costs_its_time_limit_only_once(clock):
    """One question makes several requests, and all of them must fit into the query phase."""
    calls = []
    chain = _chain(_model("a", 30.0, calls=calls), _model("b", "ok", calls=calls), timeout_s=0.05)
    for _ in range(3):
        assert _ask(chain).output == "ok"
    assert calls == ["a", "b", "b", "b"]
    clock[0] += llm.BREAKER_SECONDS + 1  # longer than after other failures
    _ask(chain)
    assert calls[-2:] == ["b", "b"]
    clock[0] += llm.HANG_SECONDS
    _ask(chain)
    assert calls[-2:] == ["a", "b"]


def test_all_fail():
    with pytest.raises(FallbackExceptionGroup) as raised:
        _ask(_chain(_model("a", _down()), _model("b", _wrong_key())))
    assert llm.classify_error(raised.value) == FailureReason.model_down
    assert [(a.model_name, a.kind) for a in raised.value.attempts] == [
        ("a", "retry"),
        ("a", "fallback"),
        ("b", "fallback"),
    ]


def test_classify():
    assert llm.classify_error(_down()) == FailureReason.model_down
    assert llm.classify_error(ModelRequestTimeout("a", 1)) == FailureReason.model_down
    assert llm.classify_error(_wrong_key()) == FailureReason.internal_error
    assert llm.classify_error(ModelRequestRejectedError("a", "no")) == FailureReason.internal_error
    assert llm.classify_error(FallbackExceptionGroup("all", [_wrong_key()])) == FailureReason.internal_error
    assert llm.classify_error(llm.NoModelAvailable("x")) == FailureReason.internal_error
    assert llm.classify_error(UnexpectedModelBehavior("x")) is None
    assert llm.classify_error(ValueError("x")) is None
    assert llm.classify_error(asyncio.CancelledError()) is None


def test_breaker_opens_and_closes(clock):
    calls = []
    a = _model("a", *[_wrong_key()] * 3, "back", calls=calls)
    chain = _chain(a, _model("b", "ok", calls=calls))
    for _ in range(3):
        _ask(chain)
    calls.clear()
    # Shared by name: a second chain skips it too.
    result = _ask(_chain(a, _model("b", "ok", calls=calls)))
    assert calls == ["b"] and result.response.failed_attempts[0].model_name == "a"
    clock[0] += llm.BREAKER_SECONDS + 1
    assert _ask(chain).output == "back"
    assert "a" not in llm._breakers


def test_all_skipped_are_tried_anyway():
    calls = []
    chain = _chain(_model("a", _wrong_key(), calls=calls), _model("b", _wrong_key(), calls=calls))
    for _ in range(4):
        calls.clear()
        with pytest.raises(FallbackExceptionGroup):
            _ask(chain)
    assert calls == ["a", "b"]


def test_a_rejected_request_does_not_open_the_breaker():
    calls = []
    chain = _chain(_model("a", ModelRequestRejectedError("a", "no"), calls=calls), _model("b", "ok"))
    for _ in range(4):
        _ask(chain)
    assert len(calls) == 4


@pytest.mark.parametrize("first_error", [False, True], ids=["in the call", "while waiting to retry"])
def test_cancellation_passes_through(first_error):
    calls = []
    steps = (_down(), "no") if first_error else (30.0,)
    chain = llm._chain([_model("a", *steps, calls=calls), _model("b", "ok", calls=calls)], 60, retry_delay_s=30)

    async def run():
        task = asyncio.create_task(Agent(chain).run("hi"))
        await asyncio.sleep(0.05)
        task.cancel()
        await task

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run())
    assert calls == ["a"] and not llm._breakers


def _claude_error(status):
    response = SimpleNamespace(status_code=status, headers={}, request=None)
    return anthropic.APIStatusError("ant-SECRET-2", response=response, body=None)


def _google_error(status, reason="OTHER"):
    return google_errors.ClientError(status, {"error": {"message": "gem-SECRET-1", "details": [{"reason": reason}]}})


@pytest.fixture
def providers(monkeypatch):
    """Fake providers. `answers` maps a model name to an error, or to seconds of waiting."""
    answers, asked = {}, []

    async def look_up(name):
        asked.append(name)
        answer = answers.get(name, 0)
        if isinstance(answer, Exception):
            raise answer
        await asyncio.sleep(answer)

    class Claude:  # `_find_problem` tells the two apart by class
        client = SimpleNamespace(models=SimpleNamespace(retrieve=look_up))

    class Google:
        client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(get=lambda *, model: look_up(model))))

    monkeypatch.setattr(llm, "AnthropicProvider", Claude)
    monkeypatch.setattr(
        llm, "_connection", lambda name, settings: (None, Claude() if name.startswith("claude") else Google())
    )
    return SimpleNamespace(answers=answers, asked=asked)


CLAUDE = ("claude-sonnet-5-6", "claude-haiku-5-5")
GEMINI = ("gemini-helium", "gemini-4-hydrogen", "gemini-3.5-flash-lite")
WRONG_CLAUDE = dict.fromkeys(CLAUDE, _claude_error(401))
WRONG_GEMINI = dict.fromkeys(GEMINI, _google_error(400, "API_KEY_INVALID"))


async def test_check_keys_all_fine(providers):
    assert await llm.check_keys(_settings(**KEYS)) == []
    assert sorted(providers.asked) == sorted(CLAUDE + GEMINI)  # each model once


@pytest.mark.parametrize(
    ("answers", "variable"), [(WRONG_CLAUDE, "ANTHROPIC_API_KEY"), (WRONG_GEMINI, "GEMINI_API_KEY")]
)
async def test_check_keys_one_wrong_key(providers, caplog, answers, variable):
    providers.answers.update(answers)
    [text] = await llm.check_keys(_settings(**KEYS))
    assert variable in text and "SECRET" not in text + caplog.text


async def test_check_keys_no_usable_key(providers):
    providers.answers.update({**WRONG_CLAUDE, **WRONG_GEMINI})
    with pytest.raises(llm.NoModelAvailable) as raised:
        await llm.check_keys(_settings(**KEYS))
    assert len(raised.value.args) == 2
    with pytest.raises(llm.NoModelAvailable, match="GEMINI_API_KEY"):
        await llm.check_keys(_settings(gemini_api_key="k"))


async def test_check_keys_unknown_model(providers):
    providers.answers["gemini-helium"] = _google_error(404)
    [text] = await llm.check_keys(_settings(**KEYS))
    assert "'gemini-helium'" in text and "MAIN_MODELS" in text
    # Fine for the main chain, but the safety check has nothing else.
    with pytest.raises(llm.NoModelAvailable):
        await llm.check_keys(_settings(gemini_api_key="k", gate_models=["gemini-helium"]))


@pytest.mark.parametrize(
    "answer", [5.0, OSError("gem-SECRET-1"), _claude_error(500), _google_error(429), _google_error(400)]
)
async def test_check_keys_does_not_blame_the_key_for_an_outage(providers, monkeypatch, caplog, answer):
    monkeypatch.setattr(llm, "_KEY_CHECK_S", 0.05)
    providers.answers.update(dict.fromkeys(CLAUDE + GEMINI, answer))
    assert await llm.check_keys(_settings(**KEYS)) == []
    assert "could not be looked up" in caplog.text and "SECRET" not in caplog.text


def test_estimate_cost():
    tokens = RequestUsage(input_tokens=10, output_tokens=10)
    assert llm.estimate_cost("gemini-3.5-flash-lite", tokens) > 0
    assert llm.estimate_cost("gemini-99-unknown", tokens) is None
    assert llm.estimate_cost("gpt-unknown", tokens) is None


def test_cached_tokens_have_their_own_prices():
    """Per million: $2 normal, $2.50 written to the cache, $0.10 read from it, $10 output."""
    tokens = RequestUsage(input_tokens=10_000, cache_read_tokens=6_000, cache_write_tokens=3_000, output_tokens=1_000)
    expected = (1_000 * 2 + 3_000 * 2.5 + 6_000 * 0.1 + 1_000 * 10) / 1_000_000
    assert llm.estimate_cost("claude-sonnet-5-6", tokens) == pytest.approx(expected)
