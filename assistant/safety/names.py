"""Finds people's names in what a user types, with word lists and the words around a name.

1. Split the text into runs: neighbouring words that could form a name, so no everyday word, product word,
   place or brand, unless it is also a first name or surname.
2. Keep a run if one of the rules in `_is_name` holds.

An unusual word after a clear cue is masked even if it is no name. `Masker.note_public` repairs the session.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from functools import lru_cache

from assistant.safety.phrases import Phrases, Span, plain, read_list

_WORD = re.compile(r"[^\W\d_](?:[\w'’-]|\.(?=\w))*")
_PARTICLES = frozenset("al bin da de del den der di dos du el la le ten van von y ó".split())

# What stands before a name. After a title, any word is a name.
_TITLE = re.compile(r"\b(?:mr|mrs|ms|dr|(?-i:Miss))\.? $", re.I)
_PERSON = re.compile(r"\b(?:customer|shopper|buyer|user|someone|person|named|called) $", re.I)
_CUE = re.compile(
    r"\b(?:(?:orders?|purchases?|returns?|basket|history|spending|spend|refunds?|e-?mail|phone|number|address|details"
    r"|profile|account) (?:for|by|of)|(?:bought|ordered|purchased|returned|placed|made) by|who(?: is|['’]s| was)) $",
    re.I,
)
_WEAK_CUE = re.compile(r"\b(?:did|do|does|has|have|had|is|was|about|contact) $", re.I)
_BUSINESS = re.compile(r"\b(?:client|company|supplier|vendor|partner)s? $", re.I)
# What stands after a name
_ACTS = re.compile(
    r"['’]s? (?:\w+ )?(?:orders?|purchases?|returns?|basket|history|spending|refunds?|e-?mail|phone|address|account)\b"
    r"| (?:(?:usually|last|ever|also|has|have) )?(?:buy|bought|order|ordered|purchased?|spend|spent|return|returned"
    r"|cancel|cancell?ed|complained|called|asked|lives?|wants?)\b",
    re.I,
)
_BEFORE = 40  # characters that the longest cue needs


@dataclass(frozen=True)
class _Word:
    start: int
    end: int  # without a possessive 's
    bare: str
    capital: bool
    first_name: bool
    common: bool
    product: bool
    brand: bool
    place: bool
    surname_only: bool = False  # a place or brand that no name can start with: "Holloway"


@lru_cache(maxsize=None)
def _list(name: str) -> frozenset[str]:
    return frozenset(entry.lower() for entry in read_list(name))


@lru_cache(maxsize=None)
def _names(name: str) -> frozenset[str]:
    return frozenset(plain(entry) for entry in read_list(name))


@lru_cache(maxsize=1)
def _places() -> Phrases:
    return Phrases(read_list("places.txt"))


def is_common(word: str) -> bool:
    """An everyday word such as "orders" or "dropped"."""
    return _in_list(word, "common_words.txt")


def _in_list(word: str, name: str) -> bool:
    """Is the word, or each part of a word with hyphens, on the list, with or without a usual ending?"""
    known = _list(name)
    parts = [part for part in word.split("-") if len(part) > 1] or [word]  # "V-neck"
    if len(parts) > 1 and parts[0] in _PARTICLES:
        return False  # "El-Sayed", where "sayed" would pass as a form of "say"
    return all(part in known or any(stem in known for stem in _stems(part)) for part in parts)


def _stems(word: str) -> Iterator[str]:
    for ending in ("ies", "ied", "iest"):
        if len(stem := word.removesuffix(ending)) > 2 and stem != word:  # not the name "Saied", from "say"
            yield stem + "y"  # categories, supplied, busiest
    # Not "est": "Forrest" and "Everest" would pass as forms of "for" and "ever". Such words are on the list.
    for ending in ("s", "es", "d", "ed", "ing", "ly", "'s"):
        stem = word.removesuffix(ending)
        if stem != word and len(stem) > 1:
            yield stem
            yield stem + "e"  # comparing
            if len(stem) > 3 and stem[-1] == stem[-2]:
                yield stem[:-1]  # dropped


def find_names(text: str, brands: Phrases, hidden: list[Span]) -> list[Span]:
    """The spans of all names. `hidden` are parts of the text to skip, such as placeholders."""
    runs = _runs(text, _words(text, _covered(text, brands), _covered(text, _places()), hidden))
    return [(run[0].start, run[-1].end) for run in runs if _is_name(text, run)]


def _is_name(text: str, run: list[_Word]) -> bool:
    before, after = text[max(run[0].start - _BEFORE, 0) : run[0].start], text[run[-1].end : run[-1].end + _BEFORE]
    word, single = run[0], len(run) == 1
    if single and (len(word.bare) < 2 or _BUSINESS.search(before)):
        return False  # "Client X", "client Morgan"
    if _TITLE.search(before) or _PERSON.search(before):
        return True  # "mr brown", "customer björn"
    if not single:
        return True  # "priya sharma", "Mbali Dlamini"
    cue = bool(_CUE.search(before) or _ACTS.match(after))
    if word.place or _product_follows(after):
        return False  # "orders for Victoria", "the Kate boot cut"
    if word.brand:
        return cue  # "Laura's orders", but not "What about Laura?"
    weak_cue = bool(_WEAK_CUE.search(before))
    if word.product or word.common:
        return cue or weak_cue  # "What did Dylan buy?", but not "Dylan and Audrey"
    # "Compare Priya with ...", and for an unknown word "orders by hiroko" or "Did Hargreaves ..."
    return word.first_name or cue or (weak_cue and word.capital)


def _product_follows(after: str) -> bool:
    match = _WORD.match(after, 1)
    word = match[0].lower() if match and after[0] == " " else ""
    return bool(word) and _in_list(word, "product_words.txt") and not is_common(word)


def _covered(text: str, phrases: Phrases) -> dict[int, bool]:
    """Position of each character in a phrase -> whether the phrase has several words."""
    return {at: " " in text[start:end] for (start, end), _ in phrases.find(text) for at in range(start, end)}


def _words(text: str, brands: dict[int, bool], places: dict[int, bool], hidden: list[Span]) -> Iterator[_Word]:
    """The words that could be part of a name. All others separate the runs."""
    first_names, surnames = _names("first_names.txt"), _names("surnames.txt")
    skipped = {position for span in hidden for position in range(*span)}
    for match in _WORD.finditer(text):
        start, end = match.span()
        if start in skipped or brands.get(start) or places.get(start):
            continue
        raw = match[0].replace("’", "'")
        stripped = raw.rstrip("'-")
        stripped = stripped[:-2] if stripped.lower().endswith("'s") else stripped
        bare = stripped.lower()
        capital = raw[0].isupper()
        word = _Word(
            start,
            start + len(stripped),
            bare,
            capital,
            first_name=plain(bare) in first_names,
            common=is_common(bare),
            product=_in_list(bare, "product_words.txt"),
            brand=start in brands,
            place=start in places,
        )
        before = text[max(start - _BEFORE, 0) : start]
        listed = word.first_name or plain(bare) in surnames
        if (
            _TITLE.search(before)
            or (listed and (capital or not word.common or _PERSON.search(before)))
            or bare in _PARTICLES
            or not (word.common or word.product or word.brand or word.place)
        ):
            yield word
        elif not (word.common or word.product):
            yield replace(word, surname_only=True)


def _runs(text: str, words: Iterable[_Word]) -> Iterator[list[_Word]]:
    """Neighbouring words. A particle such as "van" is only kept between two others."""
    run: list[_Word] = []
    for word in [*words, None]:
        joined = word and run and text[run[-1].end : word.start] in (" ", ". ", "  ")
        if joined and word.surname_only:
            first = run[-1]
            joined = first.first_name and not (first.product or first.brand or first.place)
        if run and not joined:
            while run and run[-1].bare in _PARTICLES:
                run.pop()
            if run:
                yield run
            run = []
        if word and (joined or not (word.surname_only or word.bare in _PARTICLES)):
            run.append(word)
