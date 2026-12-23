"""The offline evaluation cases run with every test run, and all case files must be valid."""

import pytest

from evals.__main__ import OFFLINE, check_offline, load, states

FULL = load("full")


@pytest.mark.parametrize("case", [c for c in FULL if c["feature"] in OFFLINE], ids=lambda c: f"{c['feature']}-{c['id']}")
def test_offline_case(case):
    assert check_offline(case) == []


def test_sets():
    keys = [(case["feature"], case["id"]) for case in FULL]
    assert len(set(keys)) == len(keys) and all(case["issue"] for case in FULL)
    assert {name for case in FULL for name in case.get("sets", [])} == {"pr", "golden"}
    assert 0 < len(load("pr")) < len(FULL) and 0 < len(load("golden")) < len(FULL)
    assert {case["feature"] for case in load("pr")} == {case["feature"] for case in FULL}


@pytest.mark.parametrize(
    ("text", "truth", "expected"),
    [
        ("Revenue was $12,345.67", 12345.67, True),
        ("about $12.3k", 12345.67, True),
        ("$12,346", 12345.67, True),
        ("$12,344", 12345.67, False),
        ("1,008 sign-ups", 1006, False),
        ("a rate of 28.6%", 28.571, True),
        ("$1.2 million", 1_234_000, True),
        ("nothing", 0, False),
    ],
)
def test_states(text, truth, expected):
    assert states(text, truth) is expected
