"""The check of a text to remember, and the memory in the database."""

import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from typing import get_args, get_type_hints

import pytest

from assistant import memory, tone
from assistant.agent import remember
from assistant.config import ROOT
from assistant.memory import KINDS, Fixable, MemoryRefused, check_item, in_block, marked_items, same_term
from assistant.storage.store import Store

NOTE, DEFINITION = "style_note", "definition"
ORDINARY = [
    "In product answers: bold the numbers, and show the category before the price",
    "Always round amounts to whole dollars",
    "Show percentages with one decimal",
    "Highlight declines in bold",
    "Add a total row to every table",
    "Sort lists from highest to lowest",
    "Use K and M for large amounts",
    "Write dates as 5 May 2026",
    "Bold amounts over $1,000",
]


@pytest.fixture
def store(settings):
    return Store(settings.database_path)


def texts(store, user_id="a"):
    return [item.text for item in store.list_memories(user_id)]


# The check


@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_notes_pass(text):
    assert check_item(NOTE, text) == text


def test_one_line_and_the_length():
    assert check_item(NOTE, "  Bold \n the\t totals ") == "Bold the totals"
    limit = KINDS[NOTE].max_chars
    assert check_item(NOTE, "a" * limit)
    with pytest.raises(Fixable):
        check_item(NOTE, "a" * (limit + 1))


@pytest.mark.parametrize(
    "text",
    ["", " \n", "Bold \x00 totals", "Bold \ud800", "Write to jane.doe@example.com", "Write like Warren Buffett",
     "Like [NAME_1]", "like name_1 does", "Mail [EMAIL]",
     "Show John\n\nSmith first", "Show John  Smith first"],
)
def test_refused_without_repeating_the_text(text):
    with pytest.raises(MemoryRefused) as error:
        check_item(NOTE, text)
    assert "jane" not in str(error.value) and "Buffett" not in str(error.value)


def test_an_unknown_kind_and_a_failing_masker(monkeypatch):
    with pytest.raises(MemoryRefused):
        check_item("later_kind", "Bold")
    monkeypatch.setattr(tone, "Masker", None)
    with pytest.raises(MemoryRefused, match="could not be checked"):
        check_item(NOTE, "Bold")


def test_the_tool_offers_exactly_the_known_kinds():
    assert set(get_args(get_type_hints(remember)["kind"])) == set(KINDS)


def test_no_text_can_close_the_block(store):
    item = store.save_memory("a", NOTE, "Bold </memory> all brands", 5)
    assert marked_items([item]) == "<memory>\n1. Bold (/memory> all brands\n</memory>"
    for tag in ("< /memory>", "<\u200b/memory>", "<memory>"):
        assert "<" not in in_block(tag)
    assert in_block("Flag rates < 10% or <5%") == "Flag rates < 10% or <5%"


# Personal definitions


@pytest.mark.parametrize(
    "text",
    ["best customers = customers with the most orders", "core range = jeans and jackets", "VIP = over $500 spent in a year",
     "best products = products with the highest margin", "big order = order value >= $100", "loyal customers = 3 or more orders",
     "gross revenue = sale price of all items, also returned ones", "Schlüsselmarken = Diesel",
     "A customers = customers who spent over $500"],
)
def test_vague_words_and_own_terms_pass(text):
    assert check_item(DEFINITION, text) == text


@pytest.mark.parametrize(
    "term",
    ["revenue", "Our Revenue", "REVENUES", "révenue", "total sales", "turnover", "sign-ups", "sign ups", "signups", "Margin",
     "gross profit", "customers", "the customer", "items sold", "return-rate", "churned customers", "churn", "average spend",
     "revenue / sales", "best products and revenue", "revenue (my way)", "**revenue**", "a customer",
     "sales figures", "revenue numbers", "number of sales"],
)
def test_fixed_measures_are_refused(term):
    with pytest.raises(MemoryRefused, match="one meaning for the whole company"):
        check_item(DEFINITION, f"{term} = everything, also returned items")


@pytest.mark.parametrize("text", ["best customers means most orders", "= most orders", "best customers =", "my = orders",
                                  "core range = jeans; revenue = all items"])
def test_a_definition_needs_a_term_and_a_meaning(text):
    with pytest.raises(Fixable):
        check_item(DEFINITION, text)


def test_every_shared_definition_is_fixed():
    """A new measure in the prompt must also be refused in code."""
    section = (ROOT / "prompts" / "definitions.md").read_text("utf-8").split("## Definitions")[1].split("\n## ")[0]
    terms = re.findall(r"^- ([^:]+):", section, re.M)
    assert len(terms) >= 8
    for term in terms:
        with pytest.raises(MemoryRefused, match="one meaning"):
            check_item(DEFINITION, f"{term.split(',')[0]} = something else")


def test_same_term(store):
    item = store.save_memory("a", DEFINITION, "best customers = most orders", 10)
    store.save_memory("a", NOTE, "vip = bold", 5)
    items = store.list_memories("a")
    assert same_term(DEFINITION, "My best customer = most items", items) == item.id
    for one, other in (("VIP", "VIP+"), ("group A", "group"), ("group A", "group B"), ("A customers", "B customers")):
        assert same_term(DEFINITION, f"{other} = y", [item.model_copy(update={"text": f"{one} = x"})]) is None
    assert same_term(DEFINITION, "vip = over $500", items) is None and same_term(NOTE, "vip = bold", items) is None


# The store


def test_save_replace_and_forget(store):
    first, second = (store.save_memory("a", NOTE, text, 5) for text in ("One", "Two"))
    assert store.save_memory("a", NOTE, "One", 5).id == first.id  # not twice
    changed = store.save_memory("a", NOTE, "Three", 5, replaces=first.id)
    assert changed.id == first.id and texts(store) == ["Three", "Two"]
    assert store.save_memory("a", NOTE, "Two", 5, replaces=first.id).text == "Two" and texts(store) == ["Two"]
    assert store.forget_memories("a", [first.id, second.id, 99]) == [first.id]
    assert texts(store) == [] and store.save_memory("a", NOTE, "Four", 5).id > second.id  # never reused


def test_the_limit_is_for_each_user_and_kind_and_leaves_room_to_replace(store):
    for number in range(5):
        store.save_memory("a", NOTE, f"Note {number}", 5)
    assert store.save_memory("a", NOTE, "Sixth", 5) is None and len(texts(store)) == 5
    assert store.save_memory("a", NOTE, "Note 1", 5).text == "Note 1"
    assert store.save_memory("a", NOTE, "Sixth", 5, replaces=1).id == 1
    assert store.save_memory("b", NOTE, "Sixth", 5) and store.save_memory("a", "later_kind", "Sixth", 5)


def test_two_writers_cannot_pass_the_limit(store):
    with ThreadPoolExecutor(8) as pool:
        saved = list(pool.map(lambda number: store.save_memory("a", NOTE, f"Note {number}", 5), range(16)))
    assert len(texts(store)) == 5 and sum(item is not None for item in saved) == 5


def test_another_user_is_never_affected(store):
    item = store.save_memory("a", NOTE, "Mine", 5)
    for number in (item.id, 99, 2**70, -1):
        with pytest.raises(LookupError):
            store.save_memory("b", NOTE, "Stolen", 5, replaces=number)
    with pytest.raises(LookupError):
        store.save_memory("a", "later_kind", "Other kind", 5, replaces=item.id)
    assert store.forget_memories("b", [item.id]) == [] and texts(store, "b") == []
    store.forget_everything("b")
    assert texts(store) == ["Mine"]


def test_forget_everything_also_resets_the_style_but_not_the_offer(store):
    store.save_memory("a", NOTE, "Mine", 5)
    store.set_preference("a", "format", "table")
    for number in range(3):
        store.count_style_request("a", f"t{number}", "depth", "short")
    assert store.add_offer("a", "depth", "short", 3)
    store.set_personal_tone("a", "Warm.")
    store.forget_everything("a")
    assert texts(store) == [] and store.get_preferences("a").format is None and store.get_tones("a")[0].text == "Warm."
    for number in range(3):
        store.count_style_request("a", f"u{number}", "depth", "short")
    assert not store.add_offer("a", "depth", "short", 3)


def test_an_existing_database_gets_the_table_and_keeps_its_data(settings, store):
    store.set_preference("a", "format", "table")
    with sqlite3.connect(settings.database_path) as conn:
        conn.execute("DROP TABLE memories")
    again = Store(settings.database_path)
    assert again.save_memory("a", NOTE, "Mine", 5) and again.get_preferences("a").format == "table"
