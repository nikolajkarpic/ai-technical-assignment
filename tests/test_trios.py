"""The sample trios in golden_bucket/trios.toml. Offline: whether the queries give sensible results was checked by hand."""

import datetime as dt
import re
import tomllib

import pytest

from assistant.config import ROOT
from assistant.data.sql_guard import guard
from assistant.safety.masking import Masker
from assistant.safety.names import is_common
from assistant.safety.phrases import default_brands

DATASET = "bigquery-public-data.thelook_ecommerce"
FILE = (ROOT / "golden_bucket/trios.toml").read_text(encoding="utf-8")
TRIOS = tomllib.loads(FILE)["trio"]
IDS = {
    "compare-two-states", "explain-churn-change", "quarterly-report", "top-customers", "compare-two-products",
    "monthly-revenue",
}  # fmt: skip
TYPES = {
    "id": str, "question": str, "also_asked": list, "sql": str, "report": str, "definitions": list,
    "status": str, "author": str, "version": int, "checked_on": dt.date,
}  # fmt: skip
# Numbers that belong to the method. Everything else in a report would be a result.
METHOD = re.compile(r"\b(?:12 (?:full calendar )?months|fewer than 30|at most 20 rows)\b|^\d\. ", re.I | re.M)
RESULT = re.compile(r"\d|[%$€£]")

each_trio = pytest.mark.parametrize("trio", TRIOS, ids=lambda trio: trio.get("id", "?"))


def results_in(report):
    return RESULT.findall(METHOD.sub("", report))


def brands_in(text):
    """Brands written like a name. Many are normal words too, such as "Guess", and do not count."""
    found = [text[start:end] for (start, end), _ in default_brands().find(text)]
    return [name for name in found if not all(is_common(word.lower()) for word in re.findall(r"\w+", name))]


def test_the_six_samples():
    assert len(TRIOS) == 6
    assert {trio["id"] for trio in TRIOS} == IDS
    assert "SAMPLES WRITTEN BY US" in FILE.partition("[[trio]]")[0]


@each_trio
def test_fields(trio):
    assert {name: type(value) for name, value in trio.items()} == TYPES
    assert all(trio[name].strip() for name in ("question", "sql", "report"))
    for name in ("also_asked", "definitions"):
        assert trio[name] and all(isinstance(text, str) and text.strip() for text in trio[name])
    assert 2 <= len(trio["also_asked"]) <= 3
    assert (trio["status"], trio["author"]) == ("approved", "sample") and trio["version"] >= 1
    assert 120 <= len(trio["report"].split()) <= 260  # three of them go into one prompt


@each_trio
def test_definitions_are_the_shared_ones(trio):
    shared = (ROOT / "prompts/definitions.md").read_text(encoding="utf-8")
    assert [name for name in trio["definitions"] if f"- {name.capitalize()}:" not in shared] == []


@each_trio
def test_sql_passes_the_check(trio, ceo, diesel):
    for scope in (ceo, diesel):
        guard(trio["sql"], scope, DATASET)


@each_trio
def test_no_private_data_or_brands(trio):
    for text in (trio["question"], *trio["also_asked"], trio["report"]):
        assert Masker().find_private(text) == []
        assert Masker().mask(text) == text  # also finds names, which find_private only knows once they were masked
        assert brands_in(text) == []


@each_trio
def test_no_results_in_the_report(trio):
    assert results_in(trio["report"]) == []
    assert re.search(r"<[^<>\n]+>", trio["report"])


def test_the_checks_themselves_find_problems():
    assert results_in("Revenue was $1,200, up 12% in 12 months.")
    assert results_in("Fewer than 45 customers bought it.")
    assert brands_in("Calvin Klein sold best.") == ["Calvin Klein"]
    assert Masker().mask("Ask Björn Lindqvist about it.") != "Ask Björn Lindqvist about it."


def test_no_running_totals():
    """Gemini copied one and called it the share of revenue."""
    text = (ROOT / "golden_bucket" / "trios.toml").read_text(encoding="utf-8")
    assert "UNBOUNDED PRECEDING" not in text
