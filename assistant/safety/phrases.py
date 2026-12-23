"""Finds known phrases, such as brands and places, in a text: one lookup per word, however long the list is."""

import re
import unicodedata
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

Span = tuple[int, int]
Key = tuple[str, ...]

_TOKEN = re.compile(r"\w+(?:['’‘`]\w+)*")
_APOSTROPHE = re.compile(r"['’‘`]")
_GAP = re.compile(r"[^\w|\n]{0,3}")  # what may stand between two words of one phrase


def key(phrase: str) -> Key:
    """The words of a phrase without case, accents, spacing and punctuation: `Levi’s` and `LEVIS`, `León` and
    `Leon` are the same."""
    return tuple(plain(_APOSTROPHE.sub("", token)) for token in _TOKEN.findall(phrase))


def plain(word: str) -> str:
    """Lower case, without accents."""
    decomposed = unicodedata.normalize("NFD", word.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


class Phrases:
    def __init__(self, phrases: Iterable[str] = ()):
        self._by_first: dict[str, set[Key]] = {}
        for phrase in phrases:
            self.add(key(phrase))

    def add(self, words: Key) -> None:
        if words:
            self._by_first.setdefault(words[0], set()).add(words)

    def find(self, text: str) -> list[tuple[Span, Key]]:
        """The longest phrase at each position. A possessive matches too, its span is without the 's."""
        if not self._by_first:
            return []
        tokens = [(match.span(), _forms(match[0])) for match in _TOKEN.finditer(text)]
        found, position = [], 0
        while position < len(tokens):
            options = [words for form in tokens[position][1] for words in self._by_first.get(form, ())]
            for words in sorted(options, key=len, reverse=True):
                if end := _match(text, tokens[position : position + len(words)], words):
                    found.append(((tokens[position][0][0], end), words))
                    position += len(words) - 1
                    break
            position += 1
        return found


def _forms(token: str) -> dict[str, int]:
    """The ways to read one word, with the length that belongs to it: `Smith's` is `smiths` or `smith`."""
    parts = _APOSTROPHE.split(plain(token))
    forms = {"".join(parts): len(token)}
    if len(parts) > 1 and parts[-1] == "s":
        forms.setdefault("".join(parts[:-1]), len(token) - 2)
    return forms


def _match(text: str, tokens: list[tuple[Span, dict[str, int]]], words: Key) -> int | None:
    if len(tokens) < len(words) or any(word not in forms for word, (_, forms) in zip(words, tokens)):
        return None
    for (left, _), (right, _) in zip(tokens, tokens[1:]):
        if not _GAP.fullmatch(text, left[1], right[0]):
            return None
    (start, _), forms = tokens[-1]
    return start + forms[words[-1]]


def read_list(name: str) -> list[str]:
    """The entries of a word list beside this file. Lines that start with # are comments."""
    lines = Path(__file__).with_name(name).read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def brand_phrases(brands: Iterable[str]) -> Phrases:
    return Phrases(name for brand in brands for name in (brand, _mojibake_fixed(brand)))


@lru_cache(maxsize=1)
def default_brands() -> Phrases:
    return brand_phrases(read_list("brands.txt"))


def _mojibake_fixed(brand: str) -> str:
    """Some names in the dataset are stored as `NygÃ¥rd` instead of `Nygård`."""
    try:
        return brand.encode("cp1252").decode("utf-8")
    except UnicodeError:
        return brand
