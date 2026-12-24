"""What a person decides about the suggestions that ratings created. Only for the developer command.

Approving adds unfinished text to a file in Git. Nothing here changes an answer: a person completes the text first.
"""

import json
import re
import shutil
import tomllib
from datetime import date
from pathlib import Path
from typing import Any

from assistant.config import ROOT, Settings
from assistant.golden.brands import brands_in
from assistant.models import Suggestion
from assistant.storage.store import Store

CASES_FILE = ROOT / "evals/cases/from_ratings.toml"  # tests replace it

_CASES_HEADER = """\
# Questions with a bad rating. Live.
#
# A case with `unfinished = true` is skipped. To complete it:
# 1. Look up what went wrong: python -m assistant trace <code>. Say it in `issue`, without figures or private data.
# 2. Set `user` to who asked (the trace shows it), or who may see what the question is about.
#    Replace [NAME_1] and the like with made-up data.
# 3. Write what the answer must do, for example with `contains`, `absent`, `truth` or `judge`. See evals/README.md and
#    the other files here.
# 4. Remove `unfinished`, and run: python -m evals from_ratings
"""

_CASE_COMMENT = "# Check the user: a suggestion does not say who asked, so this is always the CEO."

# For a person to read, so a false alarm is better than a miss.
_NUMBER = r"\d(?:[\d.,]*\d)?(?:\s?(?:k|m|bn|thousand|million|billion)\b)?"
_CUSTOMER_ID = re.compile(
    r"\b(?:(?:customer|user|shopper|buyer|client)s?(?:[ _]?(?:id|number)s?)?|ids?)\b"
    r"(?:\s+(?:is|are)\b|\s+(?:not\s+)?in\s*(?:unnest\s*)?(?=\())?[\s`'\":#=<>!(\[]*"
    r"\d+(?:['\"]?\s*(?:,|and\b|or\b|&)\s*['\"]?\d+)*",
    re.I,
)
_AMOUNT = re.compile(
    rf"[$€£¥]\s?{_NUMBER}"
    rf"|\b{_NUMBER}\s?(?:[€£¥]|(?:dollar|euro|pound|buck)s?\b|(?:usd|eur|gbp)\b)"
    rf"|\b(?:over|above|under|below|(?:more|less) than|at least|at most)\s+{_NUMBER}"
    rf"|\b\w*(?:price|cost|revenue|spend|spent|sales|amount|total)\w*\)*\s*(?:[<>=!]+|between)\s*{_NUMBER}",
    re.I,
)


class SuggestionError(Exception):
    """Why nothing was decided, in words for the person."""


def to_make_general(suggestion: Suggestion) -> list[str]:
    """The brands, customer IDs and amounts of money in it, as they are written there."""
    found = brands_in(suggestion.question)
    for query in suggestion.queries:
        found += brands_in(query, sql=True)
    for text in (suggestion.question, *suggestion.queries):
        for pattern in (_CUSTOMER_ID, _AMOUNT):
            found += [" ".join(match[0].split()) for match in pattern.finditer(text)]
    first: dict[str, str] = {}
    for text in found:
        first.setdefault(text.casefold(), text)
    return list(first.values())


def reject(store: Store, number: int) -> None:
    _open_suggestion(store, number)
    if not store.close_suggestion(number, "rejected"):
        raise _not_open(store, number)


def approve(store: Store, settings: Settings, number: int) -> str:
    """Add the draft or the unfinished case, then close the suggestion. Returns what the person must do next."""
    suggestion = _open_suggestion(store, number)
    if suggestion.kind == "example":
        path, table, entry, comment = settings.trios_path, "trio", _draft(suggestion), _steps(suggestion)
    else:
        path, table, entry, comment = CASES_FILE, "case", _case(suggestion), _CASE_COMMENT
    path = path.resolve()  # replacing a link would leave its target as it was
    try:
        old = _read(path, may_be_missing=suggestion.kind == "test")
        new = _with_entry(path, old, table, entry, comment)
        _replace(path, old, new)
    except OSError as error:
        raise SuggestionError(f"{_name(path)} could not be written ({type(error).__name__}). Nothing was changed.") from error

    closed = False
    try:
        closed = store.close_suggestion(number, "approved")
    finally:
        if not closed:  # its last rating was removed meanwhile, or the database failed
            _take_out(path, old, new, entry["id"])
    if not closed:
        raise _not_open(store, number)
    if suggestion.kind == "example":
        return (
            f'Added as a draft, "{entry["id"]}", to {_name(path)}\n'
            "The assistant does not use it yet. Complete it in that file: the comment above it says how. Then set its "
            "status to approved, run the evaluation (python -m evals golden), and commit only if it did not get worse."
        )
    return (
        f'Added as an unfinished case, "{entry["id"]}", to {_name(path)}\n'
        "The evaluation skips it until you complete it in that file: the comment at the top says how."
    )


def _open_suggestion(store: Store, number: int) -> Suggestion:
    suggestion = store.get_suggestion(number)
    if suggestion is None or suggestion.status != "open":
        raise _not_open(store, number)
    return suggestion


def _not_open(store: Store, number: int) -> SuggestionError:
    suggestion = store.get_suggestion(number)
    if suggestion is None:
        return SuggestionError(f"There is no suggestion {number}. Nothing was changed.")
    if suggestion.status == "withdrawn":
        return SuggestionError(f"Suggestion {number} was withdrawn, because its rating was changed or removed.")
    return SuggestionError(f"Suggestion {number} was already {suggestion.status}. Nothing was changed.")


# What is added. Never a comment of the user: it can hold figures of a brand


def _draft(suggestion: Suggestion) -> dict[str, Any]:
    return {
        "id": f"suggestion-{suggestion.number}",
        "question": suggestion.question,
        "also_asked": [],
        "definitions": [],
        "status": "draft",
        "author": "rating",
        "version": 1,
        "checked_on": date.today(),
        "sql": "\n;\n".join(suggestion.queries) + "\n",
        "report": "",
    }


def _steps(suggestion: Suggestion) -> str:
    general = "; ".join(_escape(text) for text in to_make_general(suggestion)) or "nothing was found, but check it"
    return f"""\
# From a good rating. Look up the answer: python -m assistant trace <code>, with {", ".join(suggestion.codes)}
# Make general: {general}
# To complete it:
# 1. Reword the question and the query, so that they fit every brand and customer. If a brand name is a normal word
#    here, list it in not_brands.
# 2. Keep one query: `sql` must be a single SELECT.
# 3. Write the report as in the samples: method, checks and wording, never results. Fill also_asked and definitions.
# 4. Set checked_on, your name as author, and the status "approved".
# 5. Run the evaluation: python -m evals golden. Commit only if it did not get worse. A draft is not used, so the
#    evaluation would not test it."""


def _case(suggestion: Suggestion) -> dict[str, Any]:
    return {
        "id": f"rating-{suggestion.number}",
        "issue": f"A user rated the answer as bad. Codes: {', '.join(suggestion.codes)}",
        "user": "ceo",  # may ask about every brand
        "turns": [suggestion.question],
        "unfinished": True,
    }


# Writing TOML, which Python can only read


def _escape(text: str) -> str:
    """For a string in double quotes. JSON has the same escapes; it leaves out some invisible characters."""
    escaped = json.dumps(text, ensure_ascii=False)[1:-1]
    return "".join(char if char.isprintable() else f"\\U{ord(char):08X}" for char in escaped)


def _toml(value: Any) -> str:
    if isinstance(value, list):
        return f"[{', '.join(map(_toml, value))}]"
    if not isinstance(value, str):
        return str(value).lower()  # a number, a date, true or false
    if "\n" not in value:
        return f'"{_escape(value)}"'
    lines = "\n".join(map(_escape, value.split("\n")))  # real line breaks, so that a query stays readable
    return f'"""\n{lines}"""'


def _with_entry(path: Path, old: bytes | None, table: str, entry: dict[str, Any], comment: str) -> bytes:
    """The content with the entry at the end, only if it reads back as exactly that."""
    try:
        before = tomllib.loads((old or b"").decode())
    except ValueError as error:  # not UTF-8 or not TOML
        raise SuggestionError(f"{_name(path)} is not valid TOML. Correct it first. Nothing was changed.") from error
    entries = before.get(table, [])
    if isinstance(entries, list) and any(isinstance(e, dict) and e.get("id") == entry["id"] for e in entries):
        # From another database, or the program ended before it could close the suggestion.
        raise SuggestionError(f'{_name(path)} already has an entry "{entry["id"]}". Rename or remove it first.')
    start = _CASES_HEADER.encode() if old is None else old
    fields = "".join(f"{name} = {_toml(value)}\n" for name, value in entry.items())
    gap = "\n" if start.endswith(b"\n") or not start else "\n\n"
    try:
        new = start + f"{gap}{comment}\n[[{table}]]\n{fields}".encode()
        correct = tomllib.loads(new.decode()) == before | {table: [*entries, entry]}
    except (ValueError, TypeError):
        correct = False
    if not correct:
        raise SuggestionError(f"The suggestion could not be added to {_name(path)}. Nothing was changed.")
    return new


# Files


def _name(path: Path) -> str:
    return str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)


def _read(path: Path, may_be_missing: bool = True) -> bytes | None:
    try:
        with path.open("r+b") as file:  # also fails if it is read-only, which replacing it would ignore
            return file.read()
    except FileNotFoundError:
        if may_be_missing:
            return None
        raise


def _replace(path: Path, old: bytes | None, new: bytes) -> None:
    """In one step, so that nobody reads half a file."""
    # ponytail: no lock, so two approvals within the same milliseconds could still lose one. Git shows it.
    if _read(path) != old:
        raise SuggestionError(f"{_name(path)} was changed by someone else at the same time. Please try again.")
    temporary = path.with_name(f"{path.name}.tmp")
    try:
        temporary.write_bytes(new)
        if old is not None:
            shutil.copymode(path, temporary)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _take_out(path: Path, old: bytes | None, new: bytes, name: str) -> None:
    try:
        if old is not None:
            _replace(path, new, old)
        elif _read(path) == new:
            path.unlink()
        else:
            raise SuggestionError
    except (OSError, SuggestionError) as error:
        raise SuggestionError(f'The suggestion was not approved. Please remove "{name}" from {_name(path)}.') from error
