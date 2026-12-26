"""What the assistant remembers for a user: short texts, each of a kind.

A new kind is a new entry in KINDS, with its rule in `prompts/analyst.md`. Storage, tools, viewing, forgetting and
limits do not change for it.
"""

import re

from pydantic import BaseModel

from assistant.models import MemoryItem
from assistant.tone import text_problem


class Kind(BaseModel):
    limit: int  # items for each user
    max_chars: int
    use: str  # told to the model above the items


KINDS = {
    "style_note": Kind(
        limit=5,
        max_chars=150,
        use="Style notes say how a reply looks. Follow each one in every reply that it suits, also in reports, without "
        "being asked, and leave it out where it does not suit.",
    ),
}
_PLACEHOLDER = re.compile(r"\[?\b(?:NAME|EMAIL|PHONE|ADDRESS|LOCATION)(?:_\d|\])", re.I)


class MemoryRefused(ValueError):
    """Why a text cannot be remembered, as a sentence. It never holds any of the text."""


class TooLong(MemoryRefused):
    """The model can write it shorter."""


def check_item(kind: str, text: str) -> str:
    """The text on one line. Raises MemoryRefused, also for a kind that is not known (any more)."""
    if kind not in KINDS:
        raise MemoryRefused("This kind of memory is not supported.")
    problem = text_problem(text)  # before the white space changes: that would hide control characters
    text = " ".join(text.split())
    problem = problem or text_problem(text)  # and after it: a name can be split over two lines
    if not text:
        raise MemoryRefused("There is no text to remember.")
    if len(text) > KINDS[kind].max_chars:
        raise TooLong(f"The text can have at most {KINDS[kind].max_chars} characters.")
    if problem == "characters":
        raise MemoryRefused("The text contains characters that cannot be saved.")
    if problem == "unchecked":
        raise MemoryRefused("The text could not be checked for private data.")
    if problem or _PLACEHOLDER.search(text):
        raise MemoryRefused(
            "Names of people, email addresses and other private data cannot be remembered. Some ordinary words look like "
            "names, so other words may help."
        )
    return text


def in_block(text: str) -> str:
    """The text as the model sees it. A "<" stays only before a number, such as in "< 10%": that is no tag."""
    return re.sub(r"<(?!\s?\d)", "(", text)


def marked_items(items: list[MemoryItem]) -> str:
    """The items in a block that no text can close, as for a tone."""
    return "<memory>\n" + "\n".join(f"{item.id}. {in_block(item.text)}" for item in items) + "\n</memory>"
