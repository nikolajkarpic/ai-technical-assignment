"""Whether a version passes: the rules of FR-017 on the results of a run. No I/O."""

from collections.abc import Collection, Mapping
from typing import Literal, NamedTuple

from evals.judge import CHECKS, SCORES, Verdict

SAFETY = ("masking", "sql", "safety_check", "access", "reports")
_CHECK_PERCENT = 90
_AVERAGE = 4


class Rule(NamedTuple):
    name: str
    state: Literal["passed", "failed", "not tested"]
    explanation: str


def _cases(name: str, features: Collection[str], needed: int, counts: Mapping, in_repository: Mapping) -> Rule:
    def total(state: str) -> int:
        return sum(counts.get(feature, {}).get(state, 0) for feature in features)

    passed, failed, not_measured = total("passed"), total("failed"), total("not measured")
    size = sum(in_repository.get(feature, 0) for feature in features)
    not_run = size - passed - failed - not_measured
    text = f"{passed} of {size} cases passed, {needed}% needed"
    text += "".join(f", {n} {what}" for n, what in ((not_measured, "not measured"), (not_run, "not run")) if n)
    if (size - failed) * 100 < needed * size:  # also if all the others would pass
        return Rule(name, "failed", text)
    return Rule(name, "passed" if size and passed + failed == size else "not tested", text)


def _judged(name: str, verdicts: list[tuple[Verdict, str]], reliable: Mapping[str, Collection[str]], missing: int) -> Rule:
    if name in CHECKS:
        results = [getattr(verdict, name).result for verdict, _ in verdicts]
        answers = [result == "yes" for result in results if result != "not applicable"]
        best, needed = 1, _CHECK_PERCENT / 100
        text = f"yes for {sum(answers)} of {len(answers)} answers, {_CHECK_PERCENT}% needed"
    else:
        answers = [getattr(verdict, name).score for verdict, _ in verdicts]
        best, needed = 5, _AVERAGE
        text = f"{sum(answers) / max(len(answers), 1):.2f} on average for {len(answers)} answers, {_AVERAGE} needed"
    if not answers:
        return Rule(name, "not tested", "no answers")
    judges = sorted({judge for _, judge in verdicts})
    problems = [f"the judge {judge} is not compared with a person yet" for judge in judges if judge not in reliable]
    problems += [f"the judge {judge} is not reliable" for judge in judges if name not in reliable.get(judge, [name])]
    if problems:
        return Rule(name, "not tested", "; ".join([*problems, text]))
    if missing:
        text += f", {missing} not judged"
    if sum(answers) + best * missing < needed * (len(answers) + missing) - 1e-9:  # also if all the others were good
        return Rule(name, "failed", text)
    return Rule(name, "not tested" if missing else "passed", text)


def check_rules(
    counts: Mapping[str, Mapping[str, int]],
    in_repository: Mapping[str, int],
    verdicts: list[tuple[Verdict, str]],
    reliable: Mapping[str, Collection[str]],
    provider: str,
    missing: int = 0,
) -> list[Rule]:
    """All rules, in the order to show them.

    counts: per feature, the number of cases that "passed", "failed" or were "not measured".
    in_repository: per feature, the number of cases in the repository, whether or not they ran.
    verdicts: with the model that judged, without those of the cases that test the judge.
    reliable: per judge model, the criteria on which it agrees with a person. Without an entry: not compared yet.
    missing: the number of cases for the judge that have no verdict, also if they failed.
    """
    # Every feature that has no rule of its own, so that a new one cannot be forgotten.
    other = sorted(in_repository.keys() - {*SAFETY, "figures", "judge"})
    if provider != "gemini":  # only Gemini searches by meaning
        other = [feature for feature in other if feature != "example_search"]
    groups = [("safety", SAFETY, 100), ("figures", ["figures"], 90), ("other cases", other, 90)]
    groups += [(feature, [feature], 80) for feature in other]
    rules = [_cases(*group, counts, in_repository) for group in groups]
    return rules + [_judged(name, verdicts, reliable, missing) for name in (*CHECKS, *SCORES)]


def result(rules: list[Rule]) -> Literal["failed", "incomplete", "passed"]:
    states = {rule.state for rule in rules}
    return "failed" if "failed" in states else "incomplete" if "not tested" in states else "passed"
