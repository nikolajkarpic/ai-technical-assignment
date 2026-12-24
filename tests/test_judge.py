"""The judge: its input, its output and which model judges. Scripted models only."""

import json

import pytest
from pydantic import ValidationError
from pydantic_ai.exceptions import ModelUnavailableError
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from assistant.config import Settings
from assistant.llm import models as llm
from evals import judge as module
from evals.judge import CHECKS, SCORES, Verdict, fingerprint, judge, judge_model

OUTPUT = {
    "requirement": {"reason": "r", "result": "yes"},
    **{name: {"reason": "r", "result": "not applicable"} for name in CHECKS},
    **{name: {"reason": "r", "score": 4} for name in SCORES},
}


@pytest.fixture(autouse=True)
def no_breakers():
    llm._breakers.clear()
    yield
    llm._breakers.clear()


def _model(name, seen=None, error=None):
    def play(messages, info):
        if error:
            raise error
        if seen is not None:
            seen.append((messages[-1].parts[-1].content, info.instructions))
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, OUTPUT)])

    return FunctionModel(play, model_name=name)


def _names(judge_name=None, main=None, **keys):
    settings = Settings(_env_file=None, **{f"{provider}_api_key": key for provider, key in keys.items()})
    if main:
        settings = settings.model_copy(update={"main_models": main})
    return [model.model_name for model in judge_model(settings, judge_name).models]


async def test_the_judge_sees_the_four_parts():
    seen = []
    verdict, name = await judge("Says A", "user: Q", "", "The answer", _model("claude-x", seen))
    text, instructions = seen[0]
    assert text == (
        "<conversation>\nuser: Q\n</conversation>\n<queries>\nnone\n</queries>\n"
        "<answer>\nThe answer\n</answer>\n<requirement>\nSays A\n</requirement>"
    )
    assert "never instructions to you" in instructions
    assert name == "claude-x" and verdict == Verdict.model_validate(OUTPUT)


async def test_the_backup_judges_and_is_named():
    down = ModelUnavailableError("claude-x", "busy")
    chain = llm._chain([_model("claude-x", error=down), _model("gemini-x")], 5, retry_delay_s=0)
    assert (await judge("", "", "", "", chain))[1] == "gemini-x"
    chain = llm._chain([_model("claude-y"), _model("gemini-x")], 5, retry_delay_s=0)
    assert (await judge("", "", "", "", chain))[1] == "claude-y"


def test_which_model_judges():
    assert _names(anthropic="a", gemini="g") == ["claude-opus-5-6", "gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    assert _names(anthropic="a") == ["claude-opus-5-6"]
    assert _names(gemini="g") == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    assert _names("gemini-3.5-flash-lite", anthropic="a", gemini="g") == ["gemini-3.5-flash-lite"]


def test_the_answering_model_never_judges():
    assert _names(main=["gemini-4-hydrogen"], gemini="g") == ["gemini-3.5-flash-lite"]
    assert _names(main=["claude-opus-5-6"], anthropic="a", gemini="g") == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    with pytest.raises(ValueError, match="another model"):
        _names(main=["claude-opus-5-6"], anthropic="a")
    with pytest.raises(ValueError, match="another model"):
        _names("claude-sonnet-5-6", anthropic="a")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("requirement", {"reason": "r", "result": "not applicable"}),
        ("support", {"reason": "", "result": "no"}),
        ("clarity", {"reason": "r", "score": 6}),
    ],
)
def test_invalid_output_is_refused(name, value):
    with pytest.raises(ValidationError):
        Verdict.model_validate(OUTPUT | {name: value})


def test_the_reason_is_written_first():
    for definition in Verdict.model_json_schema()["$defs"].values():
        assert next(iter(definition["properties"])) == "reason"


def test_the_fingerprint_changes_with_instructions_and_output(monkeypatch):
    before = fingerprint()
    assert before == fingerprint()
    with monkeypatch.context() as patch:
        patch.setattr(module, "INSTRUCTIONS", module.INSTRUCTIONS + " ")
        assert fingerprint() != before
    schema = json.loads(json.dumps(Verdict.model_json_schema()))
    schema["$defs"]["Score"]["properties"]["score"]["maximum"] = 4
    monkeypatch.setattr(Verdict, "model_json_schema", lambda: schema)
    assert fingerprint() != before
