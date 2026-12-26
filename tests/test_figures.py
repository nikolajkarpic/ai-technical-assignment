import pytest

from assistant.figures import unexplained
from assistant.models import QueryResult

SALES = QueryResult(
    columns=["brand", "revenue", "orders"],
    rows=[["Diesel", 48213.4, 640], ["Calvin Klein", 1_250_900.0, 9120], ["Levi's 501", 7311.25, 88]],
    total_rows=3,
    bytes_scanned=1,
)


@pytest.mark.parametrize(
    "text",
    [
        "$48,213.40", "$48,213", "$48.2K", "about $48,000", "$1.25 million", "$1.3M", "9,120 orders",  # rounded
        "$1,306,424.65 in total", "$1,202,686.60 more", "9,848 orders", "$75.33 per order", "25.9 times",  # calculated
        "Levi's 501", "an increase of 12.5%", "the top 10 of 2025", "the last 365 days",  # not checked, or a name
        "orders over $500",  # known
    ],
)  # fmt: skip
def test_explained(text):
    assert unexplained(text, [SALES], [500]) == []


@pytest.mark.parametrize("text", ["$48,713.40", "$49.2K", "$58,000", "$1.45 million", "9,210 orders", "$482,134"])
def test_not_explained(text):
    assert unexplained(f"It was {text}.", [SALES], [500]) == [text.removesuffix(" orders")]


def test_results_of_one_row_are_compared_with_each_other():
    def total(value):
        return QueryResult(columns=["n"], rows=[[value]], total_rows=1, bytes_scanned=1)

    assert unexplained("That is 1,111 more.", [total(5432), total(4321)], []) == []


def test_each_figure_is_named_once():
    assert unexplained("$9,999 now, $9,999 then, $8,888 before", [SALES], []) == ["$9,999", "$8,888"]
