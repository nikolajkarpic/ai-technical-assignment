"""The LLM judge: only for what code cannot check, such as whether an explanation is right and clear."""

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from assistant.config import ROOT, Settings
from assistant.llm.models import build_model, usable_models
from assistant.models import NonEmptyStr

CHECKS = ("intent", "support", "completeness", "interpretation")  # yes, no or not applicable
SCORES = ("clarity", "usefulness")  # 1 to 5
INSTRUCTIONS = (ROOT / "prompts" / "judge.md").read_text(encoding="utf-8")
_CLAUDE = ["claude-sonnet-5-6", "claude-haiku-5-5"]  # the first that does not answer. No Opus: too expensive
_GEMINI = ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]


# The reason comes first in each of these, so that the model writes it before it decides.
class Requirement(BaseModel):
    reason: NonEmptyStr
    result: Literal["yes", "no"]


class Check(BaseModel):
    reason: NonEmptyStr
    result: Literal["yes", "no", "not applicable"]


class Score(BaseModel):
    reason: NonEmptyStr
    score: int = Field(ge=1, le=5)


class Verdict(BaseModel):
    requirement: Requirement
    intent: Check
    support: Check
    completeness: Check
    interpretation: Check
    clarity: Score
    usefulness: Score


_agent = Agent(
    name="judge",
    output_type=Verdict,
    instructions=INSTRUCTIONS,
    retries={"output": 2},
    model_settings={"max_tokens": 16_384},  # includes thinking tokens
)


def fingerprint() -> str:
    """Changes with the instructions or the output, and then the comparison with a person must run again (FR-031)."""
    return hashlib.sha256((INSTRUCTIONS + json.dumps(Verdict.model_json_schema())).encode()).hexdigest()[:16]


def judge_model(settings: Settings, name: str | None = None) -> Model:
    """Claude (Haiku if Sonnet answers), with the Gemini models as backup, or only the named model.

    Never the model that answers first.
    """
    answering = next(iter(usable_models(settings.main_models, settings)), None)

    def usable(names: list[str]) -> list[str]:
        return [name for name in usable_models(names, settings) if name != answering]

    names = [name] if name else usable(_CLAUDE) + usable(_GEMINI)
    if answering in names or not names:
        raise ValueError("the judge must be another model than the one that answers")
    return build_model(names, settings, 60)


async def judge(requirement: str, conversation: str, queries: str, answer: str, model: Model) -> tuple[Verdict, str]:
    """The verdict, and the name of the model that gave it."""
    parts = {"conversation": conversation, "queries": queries or "none", "answer": answer, "requirement": requirement}
    text = "\n".join(f"<{name}>\n{part}\n</{name}>" for name, part in parts.items())
    result = await _agent.run(text, model=model, usage_limits=UsageLimits(request_limit=4))
    return result.output, result.response.model_name or "unknown"
