"""What the assistant remembers for a user: short texts, each of a kind.

A new kind is a new entry in KINDS, with its rule in `prompts/analyst.md`. Storage, tools, viewing, forgetting and
limits do not change for it.
"""

import re

from pydantic import BaseModel

from assistant.models import MemoryItem
from assistant.safety.phrases import plain
from assistant.tone import text_problem


class Kind(BaseModel):
    limit: int  # items for each user
    max_chars: int
    use: str  # told to the model above the items
    has_term: bool = False  # "term = meaning", with one item for each term


KINDS = {
    "style_note": Kind(
        limit=5,
        max_chars=150,
        use="Style notes say how a reply looks. Follow each one in every reply that it suits, also in reports, without "
        "being asked, and leave it out where it does not suit. They never change a query or a figure. What the current "
        "message asks for wins. Then come the saved format and depth, then these notes, then the tone, then the style of "
        "an analyst example, then the standard style.",
    ),
    "definition": Kind(
        limit=10,
        max_chars=150,
        has_term=True,
        use="Personal definitions say what this user means by a word, as term = meaning. If a question uses the term, also "
        "in similar words or another language, query with this meaning, not with the default or that of an example. Only "
        "what the current message says, or else what was agreed earlier in this chat, comes before it. Every answer and "
        "report that uses one says at the start that this is the user's own saved definition, states it, and names the "
        "standard meaning that it replaces, if there is one. They never change a fixed measure, such as revenue.",
    ),
}
# The measures in prompts/definitions.md, which mean the same for everyone, with their usual synonyms.
_FIXED_MEASURES = """customer, buyer, shopper, client, number of customers, customer count, sign-up, registration,
registered customer, registered user, revenue, sales, net revenue, net sales, sales revenue, turnover, income, margin,
profit, gross margin, gross profit, profit margin, order, purchase, number of orders, order count, number of sales, item sold,
unit sold, product sold, number of items sold, sales volume, return rate, returns rate, refund rate, average spend,
average spend per customer, average customer spend, spend per customer, average revenue per customer, churned customer,
churn, churn rate, churned, lapsed customer, lost customer"""
_NO_PART_OF_A_TERM = frozenset("the my our your total overall figure number amount".split())
_PLACEHOLDER = re.compile(r"\[?\b(?:NAME|EMAIL|PHONE|ADDRESS|LOCATION)(?:_\d|\])", re.I)


class MemoryRefused(ValueError):
    """Why a text cannot be remembered, as a sentence. It never holds any of the text."""


class Fixable(MemoryRefused):
    """The model can write it better."""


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
        raise Fixable(f"The text can have at most {KINDS[kind].max_chars} characters. Write it shorter without losing a detail.")
    if problem == "characters":
        raise MemoryRefused("The text contains characters that cannot be saved.")
    if problem == "unchecked":
        raise MemoryRefused("The text could not be checked for private data.")
    if problem or _PLACEHOLDER.search(text):
        raise MemoryRefused(
            "Names of people, email addresses and other private data cannot be remembered. Some ordinary words look like "
            "names, so other words may help."
        )
    if KINDS[kind].has_term:
        _check_term(text)
    return text


def _check_term(text: str) -> None:
    term, _, meaning = text.partition("=")
    if not _term_key(term) or not _term_key(meaning) or re.search(r"(?<![<>!=])=", meaning):  # one at a time
        raise Fixable('Write it as "term = meaning", such as "best customers = customers with the most orders".')
    fixed = set(map(_term_key, _FIXED_MEASURES.split(",")))
    if any(_term_key(part) in fixed for part in (term, *re.split(r"[,;/&()]|\b(?:and|or)\b", term, flags=re.I))):
        raise MemoryRefused(
            "Customers, sign-ups, revenue, margin, orders, items sold, return rate, average spend and churn have one "
            "meaning for the whole company. Another calculation is possible in a single answer that says so."
        )


def _term_key(term: str) -> str:
    """The same for "Our sign-ups" and "signup", but not for "VIP" and "VIP+", or "A customers" and "customers"."""
    words = re.findall(r"[^\W_]+\+*", plain(re.sub(r"^\W*an?\s", "", term)))
    return "".join(word for word in (word.removesuffix("s") for word in words) if word not in _NO_PART_OF_A_TERM)


def same_term(kind: str, text: str, items: list[MemoryItem]) -> int | None:
    """The number of the saved item for the same term, which a new text replaces."""
    if not KINDS[kind].has_term:
        return None
    key = _term_key(text.partition("=")[0])
    return next((i.id for i in items if i.kind == kind and _term_key(i.text.partition("=")[0]) == key), None)


def in_block(text: str) -> str:
    """The text as the model sees it. A "<" stays only before a number, such as in "< 10%": that is no tag."""
    return re.sub(r"<(?!\s?\d)", "(", text)


def marked_items(items: list[MemoryItem]) -> str:
    """The items in a block that no text can close, as for a tone."""
    return "<memory>\n" + "\n".join(f"{item.id}. {in_block(item.text)}" for item in items) + "\n</memory>"
