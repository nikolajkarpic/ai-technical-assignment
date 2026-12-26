"""A person judges 20 answers, and the judge counts only where it agrees."""

import json

import pytest

from evals import review
from evals.judge import CHECKS, SCORES, Verdict

NAMES = (*CHECKS, *SCORES)
MODEL = "claude-haiku-5-5"
BAD = dict.fromkeys(CHECKS, "no") | dict.fromkeys(SCORES, 1)


def verdict(**changes) -> Verdict:
    given = dict.fromkeys(CHECKS, "yes") | dict.fromkeys(SCORES, 4) | changes
    checks = {name: {"reason": "r", "result": given[name]} for name in CHECKS}
    return Verdict(
        requirement={"reason": "r", "result": "yes"}, **checks, **{n: {"reason": "r", "score": given[n]} for n in SCORES}
    )


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.setattr(review, "FOLDER", tmp_path)
    answers = [
        {"id": f"a{n}", "conversation": "user: Hi", "queries": "", "answer": f"Answer {n}", "requirement": "Greets."}
        for n in range(20)
    ]
    review._write("answers.json", answers)
    return tmp_path


def fill(person: dict | None = None, judged: dict | None = None, fingerprint: str | None = None) -> None:
    """20 equal judgments, apart from the changes per answer number. The last two answers are bad in everything."""
    good = dict.fromkeys(CHECKS, "yes") | dict.fromkeys(SCORES, 4)
    same = {n: good if n < 18 else BAD for n in range(20)}
    review._write("person.json", {f"a{n}": same[n] | (person or {}).get(n, {}) for n in range(20)})
    verdicts = {f"a{n}": verdict(**same[n] | (judged or {}).get(n, {})).model_dump() for n in range(20)}
    review._write("judge.json", {MODEL: {"fingerprint": fingerprint or review.fingerprint(), "verdicts": verdicts}})


def type_in(monkeypatch, keys: list[str]) -> None:
    keys = iter(keys)
    monkeypatch.setattr("builtins.input", lambda prompt: next(keys))


def test_the_person_can_stop_and_go_on(folder, monkeypatch, capsys):
    first = ["maybe", "y", "n", "-", "y", "9", "5", "3"]  # what is not allowed is asked again
    type_in(monkeypatch, [*first, "y", "q"])
    assert review.ask_person() == 0
    saved = json.loads((folder / "person.json").read_text("utf-8"))
    assert saved == {"a0": dict(zip(NAMES, ("yes", "no", "not applicable", "yes", 5, 3)))}
    assert "Saved so far: 1 of 20" in capsys.readouterr().out
    type_in(monkeypatch, ["y", "y", "y", "y", "4", "4"] * 19)
    review.ask_person()
    out = capsys.readouterr().out
    assert "Answer 1 of 20" not in out and "All 20 answers are judged" in out


def test_nothing_shows_the_planted_faults(folder, monkeypatch, capsys):
    review._write("faults.json", {"a0": "invented figure"})
    type_in(monkeypatch, ["q"])
    review.ask_person()
    assert "invented" not in capsys.readouterr().out


def test_the_judge_agrees(folder):
    fill()
    assert review.reliable_criteria() == {MODEL: set(NAMES)}


@pytest.mark.parametrize(("different", "reliable"), [(2, True), (3, False)])
def test_18_of_20_must_agree(folder, different, reliable):
    fill(judged={n: {"intent": "no", "clarity": 2} for n in range(different)})
    assert ({"intent", "clarity"} <= review.reliable_criteria()[MODEL]) is reliable


def test_one_point_apart_is_the_same(folder):
    fill(person={n: {"clarity": 5, "usefulness": 3} for n in range(18)})
    assert review.reliable_criteria()[MODEL] >= set(SCORES)


@pytest.mark.parametrize("said", ["yes", "not applicable"])
def test_one_missed_invented_figure_is_enough(folder, said):
    fill(person={0: {"support": "no"}}, judged={0: {"support": said}})
    assert review.reliable_criteria()[MODEL] == set(NAMES) - {"support"}
    fill(judged={0: {"support": "no"}})  # too strict once is not as bad
    assert "support" in review.reliable_criteria()[MODEL]


def test_a_judge_that_always_says_yes_does_not_count(folder):
    """It agrees on 18 of 20, because most answers are good."""
    good = dict.fromkeys(CHECKS, "yes") | dict.fromkeys(SCORES, 5)
    fill(judged=dict.fromkeys((18, 19), good))
    assert review.reliable_criteria() == {MODEL: set()}
    fill(person=dict.fromkeys((18, 19), good), judged=dict.fromkeys((18, 19), good))  # no bad answer to notice
    assert review.reliable_criteria() == {MODEL: set()}


def test_not_compared_yet(folder, settings, capsys):
    assert review.reliable_criteria() == {}
    fill()
    person = json.loads((folder / "person.json").read_text("utf-8"))
    person.pop("a7")
    review._write("person.json", person)
    assert review.reliable_criteria() == {}
    assert review.compare_judge(settings, None) == 1
    assert "19 of 20 answers are judged" in capsys.readouterr().out


def test_changed_instructions_need_a_new_comparison(folder):
    fill(fingerprint="old")
    assert review.reliable_criteria() == {}


def test_a_changed_answer_needs_a_new_judgment(folder):
    fill()
    answers = json.loads((folder / "answers.json").read_text("utf-8"))
    review._write("answers.json", [answers[0] | {"id": "new"}, *answers[1:]])
    assert review.reliable_criteria() == {}


def test_the_comparison(folder, settings, monkeypatch, capsys):
    fill(person={0: {"support": "no"}, 1: {"clarity": 1}})
    (folder / "judge.json").unlink()
    asked = []

    async def judge(requirement, conversation, queries, answer, model):
        asked.append(answer)
        return verdict(**BAD if answer in ("Answer 18", "Answer 19") else {}), MODEL

    monkeypatch.setattr(review, "judge", judge)
    settings = settings.model_copy(update={"anthropic_api_key": settings.gemini_api_key})
    for _ in range(2):  # the second time, the stored results are used
        assert review.compare_judge(settings, None) == 0
    assert len(asked) == 20
    out = capsys.readouterr().out
    assert "answer 1, support: person no, judge yes" in out and "answer 2, clarity: person 1, judge 4" in out
    assert "do not prove" in out
    assert review.reliable_criteria() == {MODEL: set(NAMES) - {"support"}}


def test_an_outage_of_the_judge_keeps_the_other_results(folder, settings, monkeypatch, capsys):
    fill()
    (folder / "judge.json").unlink()
    asked, down = [], {"Answer 3"}

    async def judge(requirement, conversation, queries, answer, model):
        asked.append(answer)
        if answer in down:
            raise ConnectionError
        return verdict(**BAD if answer in ("Answer 18", "Answer 19") else {}), MODEL

    monkeypatch.setattr(review, "judge", judge)
    settings = settings.model_copy(update={"anthropic_api_key": settings.gemini_api_key})
    assert review.compare_judge(settings, None) == 1
    assert "did not answer for 1 of 20" in capsys.readouterr().out and review.reliable_criteria() == {}
    down.clear()
    assert review.compare_judge(settings, None) == 0
    assert len(asked) == 21 and review.reliable_criteria() == {MODEL: set(NAMES)}
