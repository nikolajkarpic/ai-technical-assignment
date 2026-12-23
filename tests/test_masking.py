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
    "2026-12-01 to 2026-12-23",
    "2026-12-01 2026-12-23",
    "1-23 December",
    "Revenue was 4,312 or 505,658.49 or 1 234 567",
    "It grew by +1 234 567 or +12.50 13.70 14.80",
    "customer 84213",
    "order 1000245",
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


def test_same_value_keeps_its_placeholder_across_messages():
    masker = Masker()
    assert masker.mask("What did John Smith buy?") == "What did [NAME_1] buy?"
    assert masker.mask("Compare Maria Garcia and JOHN SMITH") == "Compare [NAME_2] and [NAME_1]"
    assert masker.mask("a@example.com, b@example.com, A@Example.com") == "[EMAIL_1], [EMAIL_2], [EMAIL_1]"
    assert masker.mask("and [NAME_1]?") == "and [NAME_1]?"


def test_placeholders_from_an_earlier_session_are_not_reused():
    assert Masker().mask("[NAME_1] and John Smith") == "[NAME_1] and [NAME_2]"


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
    brands = BRANDS_PATH.read_text(encoding="utf-8").splitlines()
    assert len(brands) == len(set(brands)) > 2000
    assert {"Calvin Klein", "Diesel", "Levi's", "Joe's Jeans"} <= set(brands)


def test_season_in_a_title_is_not_a_name():
    masker = Masker()
    text = "Rename report Spring Forecast to Summer Plan"
    assert masker.mask(text) == text
    assert masker.find_private("Sales rose in spring") == []
