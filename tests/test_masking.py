import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from assistant.safety.masking import BRANDS_PATH, Masker, mask_patterns

MASKED = [
    # names
    ("What did John Smith buy last month?", "What did [NAME_1] buy last month?"),
    ("what did john smith buy", "what did [NAME_1] buy"),
    ("John Smith's orders", "[NAME_1]'s orders"),
    ("John Smith’s orders", "[NAME_1]’s orders"),
    ('Did "John Smith" buy Levi\'s 501?', 'Did "[NAME_1]" buy Levi\'s 501?'),
    ("Show orders for Maria Garcia in Texas", "Show orders for [NAME_1] in Texas"),
    ("Compare John Smith and Maria Garcia", "Compare [NAME_1] and [NAME_2]"),
    ("Did John Smith buy Calvin Klein?", "Did [NAME_1] buy Calvin Klein?"),
    ("What did client John Smith buy?", "What did client [NAME_1] buy?"),
    ("What did Nikola Petrović buy last month?", "What did [NAME_1] buy last month?"),
    ("what did nikola petrović buy", "what did [NAME_1] buy"),
    ("orders for Maria", "orders for [NAME_1]"),
    ("orders for maria", "orders for [NAME_1]"),
    ("Show orders for Neil Young", "Show orders for [NAME_1]"),
    ("Show orders for Seán O’Brien", "Show orders for [NAME_1]"),
    ("Show orders for Olga Petrova", "Show orders for [NAME_1]"),  # Olga alone is a brand
    ("What did customer Forrest buy?", "What did customer [NAME_1] buy?"),  # no form of "for"
    ("orders by Saied last month", "orders by [NAME_1] last month"),  # no form of "say"
    ("orders by Saw Aung", "orders by [NAME_1]"),  # "saw" and "shook" are everyday words too
    ("What did customer Shook buy?", "What did customer [NAME_1] buy?"),
    ("orders by Drew Frost", "orders by [NAME_1]"),
    ("What did customer Hurt buy?", "What did customer [NAME_1] buy?"),  # "hurt", "fell", "grew", "risen" too
    ("orders by Maria Fell", "orders by [NAME_1]"),
    ("orders by Risen and orders by Grew", "orders by [NAME_1] and orders by [NAME_2]"),
    ("What did customer Everest buy?", "What did customer [NAME_1] buy?"),  # no form of "ever"
    # emails
    ("Find jane.doe@example.com and her orders", "Find [EMAIL_1] and her orders"),
    ("Find JANE@example.co.uk.", "Find [EMAIL_1]."),
    ("orders of jane at example dot com", "orders of [EMAIL_1]"),
    ("orders of jane (at) example.com", "orders of [EMAIL_1]"),
    # phone numbers
    ("Who has +381 64 123 4567?", "Who has [PHONE_1]?"),
    ("Who has +14155550123?", "Who has [PHONE_1]?"),
    ("Who has (555) 123-4567?", "Who has [PHONE_1]?"),
    ("Who has 555-123-4567?", "Who has [PHONE_1]?"),
    ("Who has 555.123.4567?", "Who has [PHONE_1]?"),
    ("Who has 555 123 4567?", "Who has [PHONE_1]?"),
    ("Who has 064/123-4567?", "Who has [PHONE_1]?"),
    ("Who has phone number 5551234567?", "Who has phone number [PHONE_1]?"),
    ("my number is 5551234567", "my number is [PHONE_1]"),
    ("call me on 555-1234", "call me on [PHONE_1]"),
    ("the customer's number is 555 123 4567", "the customer's number is [PHONE_1]"),
    ("text her at 0641234567 please", "text her at [PHONE_1] please"),
    # addresses
    ("Who lives at 12 Main Street?", "Who lives at [ADDRESS_1]?"),
    ("Who lives at 12 main street, Austin, TX 78701?", "Who lives at [ADDRESS_1]?"),
    ("Who lives at 1600 Oak Tree Ave. Apt 4B?", "Who lives at [ADDRESS_1]?"),
    ("Who lives at 5 Oak Court in Austin?", "Who lives at [ADDRESS_1] in Austin?"),
    ("Who lives at 12 rue de Rivoli?", "Who lives at [ADDRESS_1]?"),
    ("Who lives at Hauptstraße 5?", "Who lives at [ADDRESS_1]?"),
    # coordinates
    ("Customers near 44.7866, 20.4489", "Customers near [LOCATION_1]"),
    ("Customers near -33.86882, 151.20929", "Customers near [LOCATION_1]"),
    ("Customers near lat: 44.78, lon: 20.44", "Customers near [LOCATION_1]"),
    ("Customers near 44.78° N, 20.44° E", "Customers near [LOCATION_1]"),
]

UNCHANGED = [
    "Saw returns rise in May, and which brands saw growth?",
    "2026-12-01 to 2026-12-23",
    "2026-12-01 2026-12-23",
    "1-23 December",
    "Revenue was 4,312 or 505,658.49 or 1 234 567",
    "It grew by +1 234 567 or +12.50 13.70 14.80",
    "customer 84213",
    "order 1000245",
    "customer number 84213",
    "order number is 1000245",
    "the order's number is 1000245",
    "2022 2023 2024 2025",
    "customers 84213, 1000245, 99812 and 5551234567",
    "+12.5% against 13.75%",
    "| Month | Orders | Revenue |\n|---|---:|---:|\n| 2026-11 | 4,312 | 505,658.49 |\n| 2026-12 | 3120 | 45.123456 |",
    "12.5, 13.7",
    "12.3456, 13.7891, 14.1234",
    "0.12345, 0.67891",
    "12 Main categories",
    "501 Original Fit jeans",
    "Levi's 501",
    "12 Sesame Street shirts",
    "10 customers on the way to a second order",
    "How is Calvin Klein doing in Virginia?",
    "Compare Tommy Hilfiger and Ralph Lauren",
    "Why are Levi's sales down in Austin?",
    "Why are Levi’s sales down?",
    "Show revenue for Joe's Jeans",
    "Delete all reports mentioning Client X",
    "Delete reports about client Morgan",
    "Sales in Paris, Austin, Jackson and Charlotte",
    "How is Milan doing?",
    "Top customers from São Paulo, San Jose and New York",
    "Compare Germany, Brasil and the United States",
    "Orders on Monday and Friday in April, May and June",
    "orders for Outerwear & Coats on Black Friday",
    "What did customers buy at Dan Smith?",
    "Which product categories brought in the most revenue?",
    "Which countries grew fastest, and which cities fell behind?",
    "Which companies supplied us, and what led to it?",
    "Which cheapest products had the steepest drop in our busiest and slowest months?",
    "[NAME_1] and [EMAIL_1] bought Diesel on [PHONE_2]",
    "",
]


@pytest.mark.parametrize("text, expected", MASKED)
def test_private_values_are_masked(text, expected):
    assert Masker().mask(text) == expected


@pytest.mark.parametrize("text", UNCHANGED)
def test_no_false_alarms(text):
    masker = Masker()
    assert masker.mask(text) == text
    assert masker.find_private(text) == []
    assert mask_patterns(text) == text


def _sample() -> list[tuple[str, str]]:
    lines = Path(__file__).with_name("masking_sample.txt").read_text(encoding="utf-8").splitlines()
    return [tuple(line.split(" | ", 1)) for line in lines if line and not line.startswith("#")]


@pytest.mark.parametrize("kind, labelled", _sample())
def test_names_in_the_labelled_sample(kind, labelled):
    masked = Masker().mask(re.sub(r"[{}]", "", labelled))
    assert re.sub(r"\[NAME_\d+\]", "[NAME]", masked) == re.sub(r"\{.*?\}", "[NAME]", labelled)


# Fragments that lead a pattern to try many ways to match
HOSTILE = ["+" + "1" * 30 + "x ", "+1", "+1 (1", "(555) ", "1", "1.", "1.1111", "44.7866, ", "44.7866" + " " * 50, "1° "]
HOSTILE += ["a.", "a@", "a@a.", "a@a.a1.", "a at ", "a at a dot ", "a (at) b (dot) ", "Ab ", "ab ", "12 A ", "12 a ", " ", "\n"]
HOSTILE += ["12 Main Street, Aa Aa ", "Rue de la A ", "aß", "my number is 1 1 1 ", "Calvin ", "New ", "mr ", "who is ", "van "]
HOSTILE += ["jane doe ", "Kate ", "'", "a-", "[NAME_"]
HOSTILE += ["**a", "_a_ ", "a@**b", "*_~`", "\\@"]


@pytest.mark.parametrize("fragment", HOSTILE)
def test_no_text_is_slow(fragment):
    masker = Masker()
    masker.mask("customer Jane Doe, customer Kate")  # also loads the lists
    text = fragment * (20_000 // len(fragment)) + "!"
    for run, limit in (
        (lambda: masker.mask(text[-2_000:]), 0.5),
        (lambda: masker.find_private(text), 2),
        (lambda: mask_patterns(text), 2),
    ):
        start = time.perf_counter()
        run()
        assert time.perf_counter() - start < limit  # generous: about 5 times the slowest measured


def test_name_from_a_query_result_is_no_longer_private():
    masker = Masker([])
    assert masker.mask("orders for Kate and customer Jane Doe") == "orders for [NAME_1] and customer [NAME_2]"
    assert masker.find_private("The Kate jean sold 30") == ["name"]
    masker.note_public("Katerina")  # whole words only
    masker.note_public("Jane")
    assert masker.find_private("The Kate jean sold 30") == ["name"]
    masker.note_public("KATE Bootcut Jean")
    assert masker.find_private("The Kate jean sold 30") == []
    assert masker.find_private("Kate bought it, and Jane Doe too") == ["name"]
    assert masker.mask("What did Kate buy?") == "What did [NAME_1] buy?"


def test_only_names_become_public():
    masker = Masker()
    masker.mask("my number is 5551234567")
    masker.note_public("5551234567")
    assert masker.find_private("call 5551234567") == ["phone"]


def test_noting_a_whole_result_is_cheap():
    masker = Masker()
    masker.mask("orders for customer Jane Doe")
    start = time.perf_counter()
    for _ in range(100 * 5):
        masker.note_public("Calvin Klein Women's Classic Bootcut Jean, Dark Wash, 32")
    assert time.perf_counter() - start < 0.5


def test_maskers_in_several_threads():
    from assistant.safety import names, phrases

    for cached in (phrases.default_brands, names._places, names._list):
        cached.cache_clear()
    with ThreadPoolExecutor(8) as pool:
        masked = list(pool.map(lambda _: Masker().mask("orders of jane doe for Diesel in New York"), range(32)))
    assert set(masked) == {"orders of [NAME_1] for Diesel in New York"}


def test_same_value_keeps_its_placeholder_across_messages():
    masker = Masker()
    assert masker.mask("What did John Smith buy?") == "What did [NAME_1] buy?"
    assert masker.mask("Compare Maria Garcia and JOHN SMITH") == "Compare [NAME_2] and [NAME_1]"
    assert masker.mask("a@example.com, b@example.com, A@Example.com") == "[EMAIL_1], [EMAIL_2], [EMAIL_1]"
    assert masker.mask("and [NAME_1]?") == "and [NAME_1]?"


def test_placeholders_from_an_earlier_session_are_not_reused():
    assert Masker().mask("[NAME_1] and John Smith") == "[NAME_1] and [NAME_2]"


def test_find_private_sees_the_text_as_markdown_shows_it():
    assert Masker().find_private(r"Write to jane.doe\@example.com") == ["email"]
    assert Masker().find_private(r"Write to jane.doe@example\.com") == ["email"]
    assert Masker().find_private("Write to jane.doe@**example.com**") == ["email"]
    assert Masker().find_private("Write to **jane.doe**@`example.com`") == ["email"]
    assert Masker().find_private(r"Sales \~5% \(\$300\) in C:\May") == []
    assert Masker().find_private("**Diesel**: `$300`, ~~5%~~ **12.5%** * 3") == []


@pytest.mark.parametrize("invisible", ["\u200b", "\u200e", "\u202a", "\u2061", "\u2066", "\U000e0061"])
def test_invisible_characters_do_not_hide_private_data(invisible):
    masked = Masker().mask(f"Orders of jane.doe@exam{invisible}ple.com and John Sm{invisible}ith")
    assert masked == "Orders of [EMAIL_1] and [NAME_1]"
    assert Masker().find_private(f"jane.doe@exam{invisible}ple.com") == ["email"]


@pytest.mark.parametrize("space", ["\u00a0", "\u202f", "\u2009", "\u3000"])
def test_special_spaces_do_not_hide_a_name(space):
    masker = Masker()
    assert masker.mask(f"orders of Klara{space}Lindholm") == "orders of [NAME_1]"
    assert masker.find_private(f"Klara{space}Lindholm") == ["name"]


@pytest.mark.parametrize("written", ["**Klara** **Lindholm**", "_Klara Lindholm_", "__Klara__ __Lindholm__", "~~Klara~~ Lindholm"])
def test_markdown_does_not_hide_a_name(written):
    assert not re.search("Klara|Lindholm", Masker().mask(f"orders of {written} in May"))
    masker = Masker()
    masker.mask("orders of Klara Lindholm")
    for masked in (masker.mask(f"and {written}?"), masker.mask_known(f"and {written}?")):
        assert "[NAME_1]" in masked and not re.search("Klara|Lindholm|NAME_2", masked)
    assert masker.find_private(written) == ["name"]


def test_find_private_returns_only_kinds():
    text = "jane@example.com, +381 64 123 4567, 12 Main Street, 44.7866, 20.4489"
    assert Masker().find_private(text) == ["address", "email", "location", "phone"]


def test_typed_name_is_found_in_a_later_answer():
    masker = Masker()
    assert masker.find_private("John Smith spent 300") == []  # no name detection in answers
    masker.mask("What did John Smith buy? And Anne Kleinová?")
    assert masker.find_private("Customer JOHN  SMITH's total is 300") == ["name"]
    assert masker.find_private("John Smithson and [NAME_1]") == []


def test_typed_name_inside_a_brand_is_no_false_alarm():
    masker = Masker(["Calvin Klein"])
    assert masker.mask("orders for Mr Klein") == "orders for Mr [NAME_1]"
    assert masker.find_private("Calvin Klein sold 300") == []
    assert masker.find_private("Klein bought 3") == ["name"]


def test_first_name_that_is_an_everyday_word():
    masker = Masker([])
    assert masker.mask("orders for customer Rose") == "orders for customer [NAME_1]"
    assert masker.find_private("Revenue rose by 5%") == []
    assert masker.find_private("Rose bought 3 items") == ["name"]


def test_mask_patterns():
    text = "Bad value 'jane@example.com', +381 64 123 4567, 12 Main Street, 44.7866, 20.4489 for user 84213"
    assert mask_patterns(text) == "Bad value '[EMAIL]', [PHONE], [ADDRESS], [LOCATION] for user 84213"


def test_repr_shows_no_raw_values():
    masker = Masker()
    masker.mask("John Smith, jane@example.com")
    assert not any(raw in f"{masker!r} {masker}" for raw in ("John", "Smith", "jane"))


def test_long_message():
    text = ("Show revenue by month for Diesel. " * 60)[:1950] + " Orders of John Smith?"
    masked = Masker().mask(text)
    assert "Smith" not in masked and masked.count("Diesel") == text.count("Diesel")


def test_brand_file():
    comment, *brands = BRANDS_PATH.read_text(encoding="utf-8").splitlines()
    assert comment.startswith("#")
    assert len(brands) == len(set(brands)) > 2000
    assert {"Calvin Klein", "Diesel", "Levi's", "Joe's Jeans"} <= set(brands)


def test_season_in_a_title_is_not_a_name():
    masker = Masker()
    text = "Rename report Spring Forecast to Summer Plan"
    assert masker.mask(text) == text
    assert masker.find_private("Sales rose in spring") == []


def test_surname_with_a_particle():
    assert Masker().mask("Is Julie De-Long still active?") == "Is [NAME_1] still active?"
    assert Masker().mask("total spend for marc de-long") == "total spend for [NAME_1]"


def test_places_match_without_accents():
    for text in ("orders in Leon", "orders in León", "sales in Sao Paulo"):
        assert Masker().mask(text) == text


def test_masking_a_trace_learns_no_new_names():
    masker = Masker()
    masker.mask("Did Greta Lindqvist buy jeans?")
    error = "No value Greta Lindqvist in name = 'Oliver Peoples' OR title = 'Kate Dress'"
    assert masker.mask_known(error) == "No value [NAME_1] in name = 'Oliver Peoples' OR title = 'Kate Dress'"
    assert masker.find_private("Kate Dress and Oliver Peoples sold best.") == []
