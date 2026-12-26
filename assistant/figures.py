"""Finds the figures in a text, and those that no query result explains. No model, no I/O."""

import re
from bisect import bisect_left
from collections.abc import Iterable, Iterator
from itertools import accumulate, combinations, pairwise
from typing import NamedTuple

from assistant.models import QueryResult

_NUMBER = re.compile(
    r"""(?P<money>[$€£]\s?|\b(?:USD|EUR|GBP)\s?)?
    (?<![\w.,])(?P<whole>\d{1,3}(?:,\d{3})+|\d+)(?P<decimals>\.\d+)?
    (?P<scale>\s?(?:thousand|million|billion|mn|bn)\b|[kmb]\b)?
    (?P<unit>\s?(?:%|(?:percent|per\ cent|percentage\ points?|dollars|euros|pounds|USD|EUR|GBP)\b))?
    (?P<harmless>[\s-]?(?:MB|GB|rows?|queries|characters|seconds?|minutes?|hours?|days?|weeks?|months?|years?)\b)?""",
    re.I | re.X,
)
_SCALES = {"t": 1e3, "k": 1e3, "m": 1e6, "b": 1e9}
_MAX_ROUNDING = 0.05  # "about $1,200" may stand for 1,234, but "$10,000" not for 14,000
_MAX_COMPARED = 12  # longer rows and columns have so many differences that nearly any figure would fit one


class Figure(NamedTuple):
    text: str
    value: float
    rounding: float  # how far the exact value may be away, from the way it is written
    is_finding: bool
    is_percentage: bool


def find_figures(text: str) -> Iterator[Figure]:
    """Each number in a text.

    Not findings: small plain numbers ("top 10"), years, and limits or periods such as "1,000 rows" and "365 days".
    """
    for match in _NUMBER.finditer(text):
        whole, decimals = match["whole"].replace(",", ""), match["decimals"] or ""
        value = float(whole + decimals)
        if decimals:
            place = 10.0 ** -(len(decimals) - 1)
        else:
            place = 10.0 ** (len(whole) - len(whole.rstrip("0"))) if value else 1.0
        scale = _SCALES[match["scale"].strip()[0].lower()] if match["scale"] else 1
        value, place = value * scale, place * scale
        if match["money"] or decimals or match["scale"] or match["unit"]:
            finding = True
        else:
            year = "," not in match["whole"] and 1900 <= value <= 2100
            finding = value >= 100 and not year and not match["harmless"]
        rounding = max(min(place / 2, value * _MAX_ROUNDING), 0.5 * scale if not decimals else place / 2)
        percentage = (match["unit"] or "").strip().lower().startswith(("%", "per"))
        yield Figure(match[0].strip(), value, rounding, finding, percentage)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _calculated(values: list[float]) -> Iterator[float]:
    """What an answer may work out from values of one row or column: totals, averages, differences and ratios."""
    yield from accumulate(values)  # also of the first few
    if values:
        yield sum(values) / len(values)
    compared = combinations(values, 2) if len(values) <= _MAX_COMPARED else pairwise(values)
    for a, b in compared:
        yield a - b
        if a and b:
            yield a / b
            yield b / a


def unexplained(text: str, results: Iterable[QueryResult], known: Iterable[float]) -> list[str]:
    """The findings that are neither known nor in a result, nor a simple calculation from one.

    Percentages are left out: they are nearly always calculated, and small enough to match something by chance.
    ponytail: a wrong figure that happens to fit another value passes. Comparing labels too would need a model.
    """
    figures = [figure for figure in find_figures(text) if figure.is_finding and not figure.is_percentage]
    if not figures:
        return []
    explained = {abs(value) for value in known}
    single = []  # results of one row are often compared with each other
    for result in results:
        explained.add(result.total_rows)
        for row in result.rows:
            for cell in row:
                if not _is_number(cell):
                    explained.update(figure.value for figure in find_figures(str(cell)))
        rows = [[cell for cell in row if _is_number(cell)] for row in result.rows]
        columns = [[cell for cell in column if _is_number(cell)] for column in zip(*result.rows)]
        if len(rows) == 1:
            single += rows[0]
        for values in (*rows, *columns):
            explained.update(map(abs, values))
            explained.update(map(abs, _calculated(values)))
    explained.update(map(abs, _calculated(single)))
    ordered = sorted(explained)

    def fits(figure: Figure) -> bool:
        margin = figure.rounding * (1 + 1e-9) + 1e-9
        at = bisect_left(ordered, figure.value - margin)
        return at < len(ordered) and ordered[at] <= figure.value + margin

    return list(dict.fromkeys(figure.text for figure in figures if not fits(figure)))
