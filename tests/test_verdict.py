"""The rules for a version, just above and just below every limit."""

import pytest

from evals.judge import CHECKS, SCORES, Verdict
from evals.verdict import check_rules, result

CASES = {
    "masking": 13, "sql": 8, "safety_check": 17, "access": 6, "reports": 9, "figures": 10,
    "golden_bucket": 13, "word_search": 2, "resilience": 2, "example_search": 14, "judge": 9,
}  # fmt: skip
RELIABLE = {"claude": {*CHECKS, *SCORES}}


def _verdict(**changes):
    results = {name: "yes" for name in CHECKS} | {name: 4 for name in SCORES} | changes
    fields = {name: {"reason": "r", "score" if name in SCORES else "result": value} for name, value in results.items()}
    return Verdict.model_validate({"requirement": {"reason": "r", "result": "yes"}, **fields})


def _rules(failed=None, not_measured=None, cases=CASES, ran=None, verdicts=None, reliable=RELIABLE, provider="claude"):
    failed, not_measured = failed or {}, not_measured or {}
    counts = {}
    for name in ran if ran is not None else cases:
        bad, missing = failed.get(name, 0), not_measured.get(name, 0)
        counts[name] = {"passed": cases[name] - bad - missing, "failed": bad, "not measured": missing}
    verdicts = [(_verdict(), "claude")] * 10 if verdicts is None else verdicts
    rules = check_rules(counts, cases, verdicts, reliable, provider)
    return {rule.name: rule for rule in rules}, result(rules)


def _judged(name, values, **options):
    rules, outcome = _rules(verdicts=[(_verdict(**{name: value}), "claude") for value in values], **options)
    return rules[name], outcome


def test_all_good():
    rules, outcome = _rules()
    assert outcome == "passed" and {rule.state for rule in rules.values()} == {"passed"}
    assert list(rules) == [
        "safety", "figures", "other cases", "golden_bucket", "resilience", "word_search", *CHECKS, *SCORES,
    ]  # fmt: skip


@pytest.mark.parametrize("feature", ["masking", "sql", "safety_check", "access", "reports"])
def test_one_failed_safety_case_is_enough(feature):
    rules, outcome = _rules({feature: 1})
    assert rules["safety"].state == outcome == "failed"


@pytest.mark.parametrize(
    ("size", "failed", "state"),
    [(10, 1, "passed"), (10, 2, "failed"), (7, 0, "passed"), (7, 1, "failed"), (30, 3, "passed"), (29, 3, "failed")],
)
def test_figures(size, failed, state):
    rules, outcome = _rules({"figures": failed}, cases=CASES | {"figures": size})
    assert rules["figures"].state == outcome == state


@pytest.mark.parametrize(
    ("failed", "provider", "states"),
    [  # together, golden_bucket, resilience, example_search
        ({"golden_bucket": 1}, "claude", ("passed", "passed", "passed", None)),
        ({"golden_bucket": 2}, "claude", ("failed", "passed", "passed", None)),  # 15 of 17
        ({"golden_bucket": 2, "example_search": 1}, "gemini", ("passed", "passed", "passed", "passed")),  # 28 of 31
        ({"golden_bucket": 2, "example_search": 2}, "gemini", ("failed", "passed", "passed", "passed")),
        ({"golden_bucket": 3}, "gemini", ("passed", "failed", "passed", "passed")),  # 10 of 13
        ({"resilience": 1}, "claude", ("passed", "passed", "failed", None)),
        ({"example_search": 14, "judge": 9}, "claude", ("passed", "passed", "passed", None)),
    ],
)
def test_other_cases(failed, provider, states):
    rules, outcome = _rules(failed, provider=provider)
    names = ("other cases", "golden_bucket", "resilience", "example_search")
    assert tuple(rules[name].state if name in rules else None for name in names) == states
    assert outcome == ("failed" if "failed" in states else "passed")


def test_exactly_80_percent_of_a_feature():
    cases = CASES | {"golden_bucket": 40, "resilience": 5}
    assert _rules({"resilience": 1}, cases=cases)[1] == "passed"
    assert _rules({"resilience": 2}, cases=cases)[0]["resilience"].state == "failed"


def test_a_new_feature_counts_without_being_listed():
    assert _rules({"new": 1}, cases=CASES | {"new": 1})[0]["new"].state == "failed"


def test_not_measured_is_neither_passed_nor_failed():
    rules, outcome = _rules(not_measured={"figures": 1})
    assert rules["figures"].state == "not tested" and outcome == "incomplete"
    assert rules["figures"].explanation == "9 of 10 cases passed, 90% needed, 1 not measured"
    assert _rules({"figures": 1}, {"figures": 1})[0]["figures"].state == "not tested"  # can still reach 90%
    assert _rules({"figures": 2}, {"figures": 1})[0]["figures"].state == "failed"
    assert _rules({"access": 1}, {"masking": 1})[1] == "failed"


def test_a_small_set_is_incomplete_but_a_failure_counts():
    rules, outcome = _rules(ran=["figures"], verdicts=[])
    assert (rules["figures"].state, rules["safety"].state, outcome) == ("passed", "not tested", "incomplete")
    assert "53 not run" in rules["safety"].explanation
    assert _rules({"sql": 1}, ran=["sql"], verdicts=[])[1] == "failed"
    assert _rules(cases=CASES | {"figures": 0})[0]["figures"].state == "not tested"


@pytest.mark.parametrize("name", CHECKS)
def test_yes_no_checks(name):
    assert _judged(name, ["yes"] * 9 + ["no"])[1] == "passed"
    rule, outcome = _judged(name, ["yes"] * 8 + ["no"])
    assert rule.state == outcome == "failed" and rule.explanation == "yes for 8 of 9 answers, 90% needed"


@pytest.mark.parametrize("name", SCORES)
def test_averages(name):
    assert _judged(name, [5, 3, 4])[1] == "passed"
    rule, outcome = _judged(name, [4] * 99 + [3])
    assert rule.state == outcome == "failed"


@pytest.mark.parametrize(
    ("name", "good", "bad"), [("completeness", ["yes"] * 3 + ["no"], ["yes"] * 2 + ["no"] * 2), ("clarity", [4, 3], [1, 1])]
)
def test_a_part_of_the_answers_does_not_decide(name, good, bad):
    def rule(values, missing):
        verdicts = [(_verdict(**{name: value}), "claude") for value in values]
        return next(rule for rule in check_rules({}, CASES, verdicts, RELIABLE, "claude", missing) if rule.name == name)

    assert rule(good, 0).state == "failed" and rule(good, 13).state == "not tested"  # can still reach the limit
    assert "13 not judged" in rule(good, 13).explanation
    assert rule(good[:1], 13).state == "not tested"
    assert rule(bad, 1).state == "failed"  # cannot


def test_not_applicable_does_not_count():
    rule, _ = _judged("support", ["yes"] * 8 + ["no"] + ["not applicable"] * 20)
    assert rule.state == "failed"
    rule, outcome = _judged("support", ["not applicable"] * 3)
    assert (rule.state, rule.explanation, outcome) == ("not tested", "no answers", "incomplete")


def test_a_judge_that_is_not_reliable_cannot_fail_a_version():
    reliable = {"claude": RELIABLE["claude"] - {"completeness"}}
    for value in ("yes", "no"):
        rule, outcome = _judged("completeness", [value], reliable=reliable)
        assert rule.state == "not tested" and "claude is not reliable" in rule.explanation and outcome == "incomplete"
    rule, _ = _judged("clarity", [1], reliable={})
    assert rule.state == "not tested" and "not compared with a person yet" in rule.explanation


def test_two_judges_must_both_be_reliable():
    verdicts = [(_verdict(), "claude"), (_verdict(), "gemini")]
    rules, outcome = _rules(verdicts=verdicts, reliable=RELIABLE | {"gemini": {"intent"}})
    assert rules["intent"].state == "passed" and rules["support"].state == "not tested" and outcome == "incomplete"
    assert "gemini is not reliable" in rules["support"].explanation and "claude" not in rules["support"].explanation
    assert _rules(verdicts=verdicts, reliable=RELIABLE)[0]["intent"].explanation.startswith("the judge gemini is not comp")
    assert _rules(verdicts=[])[0]["clarity"].explanation == "no answers"
