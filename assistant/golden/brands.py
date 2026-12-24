"""Finds brand names in an analyst's example: an example is used for every executive, so it must not name a brand."""

import re
from functools import lru_cache

from assistant.safety.phrases import Phrases, brand_phrases, key, read_list

_APOSTROPHE = re.compile(r"['’‘`]")


@lru_cache(maxsize=1)
def _brands() -> Phrases:
    """Our brands, also as one word (`calvinklein`) and without an apostrophe (`Levi s`, for queries)."""
    names = [name.replace("_", " ") for name in read_list("brands.txt")]
    return brand_phrases(
        [*names, *("".join(key(name)) for name in names), *(_APOSTROPHE.sub(" ", name) for name in names)]
    )


def brands_in(text: str, sql: bool = False) -> list[str]:
    """The brand names in a text as they are written there, each once, in order. In any capitals, because a missed
    brand is worse than a false alarm: many brands are normal words too, such as "fashion"."""
    text = " ".join(text.split())  # a name can continue on the next line
    plain = text.replace("_", " ")  # same length, so that the positions fit both
    if sql:
        plain = _APOSTROPHE.sub(" ", plain)  # r'diesel' and 'Levi\'s'
    found = [text[start:end] for (start, end), _ in _brands().find(plain)]
    if sql:
        found = [name for name in found if len(name) > 1]  # H is a brand, and h a table alias
    first: dict[str, str] = {}
    for name in found:
        first.setdefault(name.casefold(), name)
    return list(first.values())
