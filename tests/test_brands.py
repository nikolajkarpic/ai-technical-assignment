"""Brand names in the text and the query of an analyst's example."""

import pytest

from assistant.golden.brands import brands_in


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("How did diesel do?", ["diesel"]),
        ("Calvin Klein sold best.", ["Calvin Klein"]),
        ("Compare Calvin\n  Klein with DIESEL, then diesel again", ["Calvin Klein", "DIESEL"]),
        ("Levi’s and calvinklein", ["Levi’s", "calvinklein"]),
        ("How has our monthly revenue developed?", []),
    ],
)
def test_in_a_text(text, found):
    assert brands_in(text) == found


@pytest.mark.parametrize(
    ("sql", "found"),
    [
        ("SELECT 1 FROM products WHERE LOWER(brand) = 'calvinklein'", ["calvinklein"]),
        ("SELECT SUM(sale_price) AS calvin_klein_revenue FROM order_items", ["calvin_klein"]),
        ("SELECT 1 FROM products WHERE REGEXP_CONTAINS(brand, r'diesel')", ["diesel"]),
        (r"SELECT 1 FROM products WHERE brand = 'Levi\'s'", [r"Levi\'s"]),
        ("SELECT h.id FROM order_items AS h", []),  # H is a brand too
    ],
)
def test_in_a_query(sql, found):
    assert brands_in(sql, sql=True) == found
