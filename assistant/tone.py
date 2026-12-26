"""A tone text that a user typed: the check before it is saved, used or sent to a model, and its preview.

The check is synchronous and without I/O, so the caller decides about threads. A new `Masker` needs no lock: it
has its own state, and the word lists that it shares never change after loading.
"""

import html
import logging
import re
import unicodedata
from typing import Literal

from pydantic_ai import Agent
from pydantic_ai.capabilities import RaiseContentFilterError
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from assistant.config import ROOT
from assistant.safety.masking import Masker

MAX_TONE_CHARS = 500

# What a preview rewrites. Everything in it is made up.
EXAMPLE = (
    "**Garden furniture** brought in **$48,200** from 1 to 30 November 2025, **12%** more than in October. "
    "Most of the growth came from folding chairs, with 640 units sold. "
    "The figures for 29 and 30 November are not complete yet, so the total may still rise. "
    "I suggest comparing folding chairs with last November before you plan the next order."
)

logger = logging.getLogger(__name__)


class PreviewUnavailable(Exception):
    """No preview, as a sentence for the user. No error is chained to it: that could hold a text."""

    def __init__(self):
        super().__init__("The preview is not available right now, but you can still save the tone.")


# No temperature and max_tokens with room for thinking, as in the safety check.
_preview = Agent(
    name="tone_preview",
    instructions=(ROOT / "prompts" / "tone_preview.md").read_text(encoding="utf-8"),
    model_settings={"max_tokens": 4096},
    capabilities=[RaiseContentFilterError()],
)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def marked_tone(text: str) -> str:
    """The tone in a block that it cannot close: every bracket goes, so that no spelling of a tag gets through."""
    return "<tone>\n" + text.replace("<", "(") + "\n</tone>"


def _numbers(text: str) -> set[str]:
    return set(_NUMBER.findall(re.sub(r"(?<=\d),(?=\d{3})", "", text)))


async def rewrite_example(tone: str, model: Model, timeout_s: float) -> str:
    """EXAMPLE in this tone. Raises for a failed call."""
    prompt = f"{marked_tone(tone)}\n\n<text>\n{EXAMPLE}\n</text>"
    result = await _preview.run(prompt, model=model, usage_limits=UsageLimits(request_limit=1), timeout=timeout_s)
    return result.output.strip()


def lost_figures(text: str) -> bool:
    return bool(_numbers(EXAMPLE) - _numbers(text))


class ToneRefused(ValueError):
    """Why a tone was refused, as a sentence for the user. It never holds any of the text."""


def text_problem(text: str) -> Literal["characters", "private", "unchecked"] | None:
    """Why a text from a user must not be saved or put into instructions. Also used for the memory."""
    # Cc: control characters. Cs: half characters, which SQLite cannot store.
    if any(c not in "\n\r\t" and unicodedata.category(c) in ("Cc", "Cs") for c in text):
        return "characters"
    try:
        # A new masker knows no values, so `mask_known` only cleans: accents and joined emoji are no private data.
        versions = {text, html.unescape(text)}  # Markdown shows &#64; as @
        private = any(Masker().mask(seen) != Masker().mask_known(seen) for seen in versions)
    except Exception as error:
        logger.error("Masking a text failed: %s", type(error).__name__)
        return "unchecked"
    return "private" if private else None


def check_tone(text: str) -> str:
    """The tone without spaces and line breaks at its ends. Raises ToneRefused."""
    text = text.strip(" \t\r\n")
    if not text:
        raise ToneRefused("Please describe the tone you would like, for example: warm and direct.")
    if len(text) > MAX_TONE_CHARS:
        raise ToneRefused(f"Please keep the description of the tone to {MAX_TONE_CHARS} characters or fewer.")
    problem = text_problem(text)
    if problem == "characters":
        raise ToneRefused("The tone contains characters that cannot be saved, so please type it again as plain text.")
    if problem == "unchecked":
        raise ToneRefused("The tone could not be checked for private data, so please try again.")
    if problem:
        raise ToneRefused(
            "Names of people, also famous ones, email addresses and other private data are not allowed in a tone. If you "
            "did not mean a name, use other words, or commas and small letters: some ordinary words look like names."
        )
    return text
