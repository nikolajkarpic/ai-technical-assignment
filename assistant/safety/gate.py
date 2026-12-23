"""The safety check: one model call without tools that labels and rewrites each message.

Fails closed: anything but a validated result raises `GateUnavailable`, and the message goes no further.
"""

import re

from pydantic_ai import Agent, AgentRunResult, ModelRetry, RunContext
from pydantic_ai.capabilities import RaiseContentFilterError
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from assistant.config import ROOT
from assistant.models import GateResult, Label

MAX_QUESTION_CHARS = 4000
MAX_RECENT = 6
MAX_RECENT_CHARS = 1000

# The opening bracket of our own tags. Other brackets ("orders < 5") stay as they are.
_TAG = re.compile(r"<(?=[\s/]*(?:conversation|message|user|assistant)\b)", re.I)
_PLACEHOLDER = re.compile(r"\[(?:NAME|EMAIL|PHONE|ADDRESS|LOCATION)(?:_\d+)?\]")
_NUMBER = re.compile(r"\d{2,}")  # single digits are often written as words, or pick an option


class GateUnavailable(Exception):
    """The check could not run. `__cause__` may hold message content: log its type only."""


# No temperature: Claude Haiku 5.5 refuses sampling settings.
# max_tokens includes thinking tokens; a rewritten message needs about 1,500 at most.
_agent = Agent(
    name="gate",
    output_type=GateResult,
    deps_type=str,  # the input text, for the checks below
    instructions=(ROOT / "prompts" / "gate.md").read_text(encoding="utf-8"),
    retries={"output": 1},
    model_settings={"max_tokens": 8192},
    capabilities=[RaiseContentFilterError()],  # a refusal with partial output is still a refusal
)


def _numbers(text: str) -> set[str]:
    return set(_NUMBER.findall(re.sub(r"(?<=\d),(?=\d{3})", "", text)))


@_agent.output_validator
def _check_question(ctx: RunContext[str], result: GateResult) -> GateResult:
    if result.label != Label.allowed:
        return result
    question = result.question
    if len(question) > MAX_QUESTION_CHARS:
        raise ModelRetry(f"question must have at most {MAX_QUESTION_CHARS} characters")
    message = ctx.deps.rpartition("<message>")[2]
    found = set(_PLACEHOLDER.findall(question))
    if found - set(_PLACEHOLDER.findall(ctx.deps)):
        raise ModelRetry("question contains a placeholder that is not in the input")
    if missing := set(_PLACEHOLDER.findall(message)) - found:
        raise ModelRetry(f"question must keep these placeholders from the message: {', '.join(sorted(missing))}")
    # Only asked once: "12 months" may rightly come back as "one year".
    if not ctx.last_attempt and (missing := _numbers(message) - _numbers(question)):
        raise ModelRetry(f"question lost these numbers. Keep them if they matter: {', '.join(sorted(missing))}")
    return result


def _shorten(text: str) -> str:
    """Keep the start and the end: a long answer often ends with a question to the user."""
    if len(text) <= MAX_RECENT_CHARS:
        return text
    half = MAX_RECENT_CHARS // 2
    return f"{text[:half]} ... {text[-half:]}"


def _build_input(message: str, recent: list[tuple[str, str]]) -> str:
    turns = [f"<{role}>{_TAG.sub('(', _shorten(text))}</{role}>" for role, text in recent[-MAX_RECENT:]]
    return "\n".join(["<conversation>", *turns, "</conversation>", f"<message>{_TAG.sub('(', message)}</message>"])


async def check(
    message: str, recent: list[tuple[str, str]], model: Model, timeout_s: float = 25
) -> AgentRunResult[GateResult]:
    """Check one message. `message` and `recent` ("user" or "assistant", text) are already masked."""
    try:
        text = _build_input(message, recent)
        return await _agent.run(
            text, deps=text, model=model, usage_limits=UsageLimits(request_limit=3), timeout=timeout_s
        )
    except Exception as error:  # not CancelledError, which is a BaseException
        raise GateUnavailable(f"The safety check could not run ({type(error).__name__})") from error
