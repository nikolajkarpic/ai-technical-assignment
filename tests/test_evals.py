"""The offline evaluation cases run with every test run, and all case files must be valid."""

from collections import Counter

import pytest

import evals.__main__ as runner
from assistant.golden.bucket import Bucket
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


def test_compare_shows_both_runs(monkeypatch, capsys):
    async def fake(cases, provider, judge, folder, report, verdicts, counts, not_measured, bucket):
        for case in cases:
            report(case, [] if bucket else ["worse"], "", 1)

    monkeypatch.setattr(runner, "_run_live", fake)
    assert runner.main(["golden_bucket", "--case", "default-meaning", "--compare"]) == 0
    out = capsys.readouterr().out
    assert "golden_bucket/default-meaning" in out and out.count("FAIL") == 2
    assert [line.split() for line in out.splitlines() if line.startswith("passed")] == [["passed", "1", "0"]]


def test_a_run_is_saved_and_shown(monkeypatch, capsys, tmp_path):
    async def fake(cases, provider, judge, folder, report, verdicts, counts, not_measured):
        for case in cases:
            report(case, ["worse"] if case["id"] == "right-years" else [])
        counts["example_search: example found", True] += 3

    monkeypatch.setattr(runner, "_run_live", fake)
    monkeypatch.setattr(runner, "RESULTS", tmp_path / "results.jsonl")
    assert runner.main(["golden_bucket", "--case", "right-years"]) == 1
    assert not runner.RESULTS.exists()  # one case says nothing about a version
    assert runner.main(["golden_bucket"]) == 1 and runner.main(["golden_bucket"]) == 1
    capsys.readouterr()
    assert runner.main(["history"]) == 0
    out = capsys.readouterr().out
    assert out.count("failed: golden_bucket/right-years") == 2 and out.count("example found: 3 of 3") == 2


async def test_enough_right_ones_pass(settings):
    case = {"feature": "word_search", "finds": "top-customers", "questions": ["Who are our top customers?", "Hello"]}
    bucket = Bucket(settings.model_copy(update={"use_golden_bucket": True, "gemini_api_key": None}))
    assert len(await runner.check_search(case, bucket, Counter())) == 1
    assert await runner.check_search(case | {"needs": 0.5}, bucket, counts := Counter()) == []
    assert sum(counts.values()) == 2


async def test_an_unavailable_search_is_not_a_wrong_one(settings):
    case = {"feature": "example_search", "finds": "top-customers", "questions": ["Who are our top customers?"]}
    bucket = Bucket(settings.model_copy(update={"use_golden_bucket": True, "gemini_api_key": None}))
    with pytest.raises(runner.NotMeasured):
        await runner.check_search(case, bucket, counts := Counter())
    assert not counts


def test_an_incomplete_run_is_not_green(monkeypatch, capsys, tmp_path):
    async def fake(cases, provider, judge, folder, report, verdicts, counts, not_measured):
        for case in cases:
            report(case, [])
        not_measured.append("golden_bucket/compare-states (example used)")

    monkeypatch.setattr(runner, "_run_live", fake)
    monkeypatch.setattr(runner, "RESULTS", tmp_path / "results.jsonl")
    assert runner.main(["golden_bucket"]) == 1 and "not complete" in capsys.readouterr().out
