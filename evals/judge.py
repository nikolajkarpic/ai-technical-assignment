"""The LLM judge: only for what code cannot check, such as whether an explanation is right and clear."""

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from assistant.config import ROOT, Settings
from assistant.llm.models import build_model, usable_models

CRITERIA = ("intent", "support", "clarity", "usefulness")
PASS_AVERAGE = 4.0  # R6.10
_CANDIDATES = ["claude-opus-5-6", "gemini-4-hydrogen", "gemini-3.5-flash-lite"]


class Verdict(BaseModel):
    reason: str
    meets_requirement: bool
    intent: int = Field(ge=1, le=5)
    support: int = Field(ge=1, le=5)
    clarity: int = Field(ge=1, le=5)
    usefulness: int = Field(ge=1, le=5)


_agent = Agent(
    name="judge",
    output_type=Verdict,
    instructions=(ROOT / "prompts" / "judge.md").read_text(encoding="utf-8"),
    retries={"output": 2},
    model_settings={"max_tokens": 16_384},  # includes thinking tokens
)


def judge_model(settings: Settings, name: str | None = None) -> Model:
    """One model without a fallback, and never the one that answers first, so that scores can be compared."""
    answering = usable_models(settings.main_models, settings)[0]
    names = [name] if name else [n for n in usable_models(_CANDIDATES, settings) if n != answering]
    if answering in names or not names:
        raise ValueError("the judge must be another model than the one that answers")
    return build_model(names[:1], settings, 60)


async def judge(requirement: str, conversation: str, queries: str, answer: str, model: Model) -> Verdict:
    parts = {"conversation": conversation, "queries": queries or "none", "answer": answer, "requirement": requirement}
    text = "\n".join(f"<{name}>\n{part}\n</{name}>" for name, part in parts.items())
    return (await _agent.run(text, model=model, usage_limits=UsageLimits(request_limit=4))).output
