"""Local masking of private data, without any model call or network.

`Masker` handles what a user types and the last check of an answer, `mask_patterns` error texts and logs.
Values with a format are found by `patterns`, names by `names`. Unusual names can be missed (R2.19).
"""

import re
import unicodedata
from collections.abc import Callable, Iterable
from pathlib import Path

from assistant.safety.names import find_names, is_common
from assistant.safety.patterns import FINDERS
from assistant.safety.phrases import Key, Phrases, Span, brand_phrases, default_brands, key

BRANDS_PATH = Path(__file__).with_name("brands.txt")

# What Markdown does not show: a backslash before punctuation, and the marks for bold, code, strikethrough and
# emphasis. An underscore inside a word, as in order_items, is no mark.
_MARKUP = re.compile(r"\\([!-/:-@\[-`{-~])|[*`]+|~~|(?<![^\W_])_+|_+(?![^\W_])")
_PLACEHOLDER = re.compile(r"\[(NAME|EMAIL|PHONE|ADDRESS|LOCATION)(?:_(\d{1,6}))?\]")


def as_shown(text: str) -> str:
    """Without Markdown marks, which can split an email or a name: a\\@b.com, a@**b.com**."""
    return _MARKUP.sub(r"\1", text)


def mask_patterns(text: str) -> str:
    """Mask emails, phone numbers, coordinates and street addresses in error texts and logs."""
    text = _clean(text)
    for kind, find in FINDERS:
        text = _replace(text, find(text), lambda _, kind=kind: f"[{kind}]")
    return text


class Masker:
    """Masks the messages of one chat session. Raw values stay in this object, in memory only.

    One masker is for one thread at a time. The word lists are shared and never change after loading.
    """

    def __init__(self, brands: Iterable[str] | None = None):
        self._brands = default_brands() if brands is None else brand_phrases(brands)
        self._placeholders: dict[Key, str] = {}
        self._known = Phrases()  # the keys of the placeholders
        self._public: set[Key] = set()  # names that also occur in query results
        self._counts: dict[str, int] = {}

    def mask(self, text: str) -> str:
        """Replace private values with numbered placeholders, the same value always with the same one."""
        text = _clean(text)
        self.keep_numbers(text)
        for kind, find in FINDERS:
            text = _replace(text, _find(text, find), lambda raw, kind=kind: self._placeholder(kind, raw))
        known = _find(text, lambda seen: [span for span, _ in self._find_known(seen)])
        text = _replace(text, known, lambda raw: self._placeholder("NAME", raw))  # known, so it keeps its kind
        names = _find(text, lambda seen: find_names(seen, self._brands, _placeholder_spans(seen)))
        return _replace(text, names, lambda raw: self._placeholder("NAME", raw))

    def mask_known(self, text: str) -> str:
        """Only the values masked earlier in this session. Unlike `mask`, it learns no new ones, so it is safe for
        texts that the user did not write, such as traces: a false alarm there would block later answers."""
        text = _clean(text)
        spans = _find(text, lambda seen: [span for span, words in self._find_known(seen) if words not in self._public])
        return _replace(text, spans, lambda raw: self._placeholders.get(key(as_shown(raw)), "[NAME]"))

    def keep_numbers(self, text: str) -> None:
        """Do not use the numbers of these placeholders for other values, as in a chat that is opened again."""
        for kind, number in _PLACEHOLDER.findall(text):
            self._counts[kind] = max(self._counts.get(kind, 0), int(number or 0))

    def find_private(self, text: str) -> list[str]:
        """The kinds of private data in an answer, such as "email", never the values."""
        text = _clean(text)
        if (shown := as_shown(text)) != text:
            text += "\n\n" + shown
        kinds = {kind for kind, find in FINDERS if any(True for _ in find(text))}
        for _, words in self._find_known(text):
            if words not in self._public:
                kinds.add(self._kind(words))
        return sorted(kind.lower() for kind in kinds)

    def note_public(self, text: str) -> None:
        """Tell the masker about a text from a query result. These hold no personal names, so a masked "name"
        in one, such as a product called Kate, was a false alarm and may appear in answers of this session."""
        if self._placeholders:
            self._public.update(words for _, words in self._known.find(_clean(text)) if self._kind(words) == "NAME")

    def _placeholder(self, kind: str, raw: str) -> str:
        words = key(as_shown(raw))
        if words not in self._placeholders:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            self._placeholders[words] = f"[{kind}_{self._counts[kind]}]"
            self._known.add(words)
        return self._placeholders[words]

    def _kind(self, words: Key) -> str:
        return _PLACEHOLDER.fullmatch(self._placeholders[words])[1]

    def _find_known(self, text: str) -> list[tuple[Span, Key]]:
        """Values masked earlier in this session, except inside a brand (Klein in Calvin Klein)."""
        known = self._known.find(text)
        if not known:
            return []
        safe = [span for span, _ in self._brands.find(text)] + _placeholder_spans(text)
        return [
            ((start, end), words)
            for (start, end), words in known
            if not any(a <= start and end <= b for a, b in safe)
            and not (text[start:end].islower() and is_common(text[start:end]))  # "Rose", then "revenue rose"
        ]


def _clean(text: str) -> str:
    """Without invisible format characters, such as a zero-width space, which would split a name or an email.
    Special spaces, such as the non-breaking one in text pasted from Word, become ordinary ones."""
    kinds = ((c, unicodedata.category(c)) for c in unicodedata.normalize("NFC", text))
    return "".join(" " if kind == "Zs" else c for c, kind in kinds if kind != "Cf")


def _find(text: str, find: Callable[[str], Iterable[Span]]) -> list[Span]:
    """What `find` finds in the text as typed and as Markdown shows it, as positions in the text as typed."""
    spans = list(find(text))
    hidden = {i for m in _MARKUP.finditer(text) for i in range(*m.span()) if i != m.start(1)}
    if hidden:
        kept = [i for i in range(len(text)) if i not in hidden]
        spans += [(kept[start], kept[end - 1] + 1) for start, end in find("".join(text[i] for i in kept))]
    return spans


def _placeholder_spans(text: str) -> list[Span]:
    return [match.span() for match in _PLACEHOLDER.finditer(text)]


def _replace(text: str, spans: Iterable[Span], name: Callable[[str], str]) -> str:
    merged: list[Span] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            start, end = merged[-1][0], max(end, merged.pop()[1])
        merged.append((start, end))
    parts, position = [], 0
    for start, end in merged:
        parts += [text[position:start], name(text[start:end])]
        position = end
    return "".join([*parts, text[position:]])
