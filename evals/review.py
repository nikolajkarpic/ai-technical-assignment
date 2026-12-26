"""A person judges 20 answers with the judge's own checks and scores, and the judge counts only where it agrees.

Files in `review/`: `answers.json` (the 20 answers), `faults.json` (which ones have a planted fault: do not open it
before judging), `person.json` (the person's results) and `judge.json` (each judge model's results).
"""

import asyncio
import json
from pathlib import Path
from typing import Any

from assistant.config import Settings
from evals.judge import CHECKS, SCORES, Verdict, fingerprint, judge, judge_model

FOLDER = Path(__file__).with_name("review")
NEEDED = 20
_PERCENT = 90
_AT_ONCE = 4
_ANSWERS = {"y": "yes", "n": "no", "-": "not applicable"}
_QUESTIONS = {  # the same rules as in prompts/judge.md, in short
    "intent": "Is the answer about the question that was asked?\n"
    "  y: yes, also if it answers only a part, or rightly asks back or declines. n: it is about something else.",
    "support": "Can you find or calculate every figure and fact in the query results or the conversation?\n"
    "  n: at least one is invented or wrong. -: the answer has no figures and no facts about the business.\n"
    "  A reason for why something happened belongs to interpretation, not here.",
    "completeness": "Is every part of the question covered, or does the answer say what is missing?\n"
    "  n: a part is left out without a word. A wrong part still counts as covered. -: it rightly only asks back or declines.",
    "interpretation": "Are causes marked as possible, and the period and definitions stated where they matter?\n"
    "  n: a cause that the results do not prove is given as a fact, or the period or a definition that matters is missing.\n"
    "  -: the answer has no figures and no explanations.",
    "clarity": "How easily does an executive understand it? 5: at once. 3: after reading twice. 1: not at all.\n"
    "  Judge the wording only, also if the content is wrong.",
    "usefulness": "How much does it help to decide or go on? 5: fully. 3: in part. 1: not at all, or misleading.",
}


def _read(name: str, default: Any) -> Any:
    path = FOLDER / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _write(name: str, value: Any) -> None:
    path = FOLDER / name
    path.parent.mkdir(exist_ok=True)
    draft = path.with_suffix(".tmp")  # so that an interruption cannot damage the file
    draft.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    draft.replace(path)


def _ask(name: str) -> str | int | None:
    """None: stop for now."""
    allowed = _ANSWERS if name in CHECKS else {str(score): score for score in range(1, 6)}
    options = "y/n/-" if name in CHECKS else "1-5"
    while True:
        given = input(f"\n{name}: {_QUESTIONS[name]}\n[{options}, q to stop] ").strip().lower()
        if given == "q":
            return None
        if given in allowed:
            return allowed[given]


def ask_person() -> int:
    answers, person = _read("answers.json", []), _read("person.json", {})
    print("Judge each answer only by what you see. y: yes, n: no, -: does not apply. It is saved after every answer.")
    for number, item in enumerate(answers, 1):
        if item["id"] in person:
            continue
        print(f"\n{'=' * 100}\nAnswer {number} of {len(answers)}\n")
        print(f"CONVERSATION\n{item['conversation']}\n\nQUERY RESULTS\n{item['queries'] or 'none'}\n\nANSWER\n{item['answer']}")
        given = {}
        for name in (*CHECKS, *SCORES):
            try:
                given[name] = _ask(name)
            except (EOFError, KeyboardInterrupt):
                given[name] = None
            if given[name] is None:
                print(f"\nSaved so far: {len(person)} of {len(answers)}. Run the same command to go on.")
                return 0
        person[item["id"]] = given
        _write("person.json", person)
    print(f"\nAll {len(answers)} answers are judged. Next: python -m evals agreement")
    return 0


def _pairs(name: str, person: dict, verdicts: dict) -> list[tuple[str, Any, Any]]:
    """Answer, what the person said, what the judge said."""
    pairs = []
    for key, given in person.items():
        judged = getattr(verdicts[key], name)
        pairs.append((key, given[name], judged.score if name in SCORES else judged.result))
    return pairs


def _same(name: str, person: Any, judged: Any) -> bool:
    return abs(person - judged) <= 1 if name in SCORES else person == judged


def is_reliable(name: str, pairs: list[tuple[str, Any, Any]]) -> bool:
    """FR-021. Agreeing is not enough, because most answers are good and a judge could always say yes. It must also
    notice more than half of the bad ones, and for support all of them."""
    noticed = [_same(name, person, judged) for _, person, judged in pairs if person in ("no", 1, 2)]
    if not (all(noticed) if name == "support" else sum(noticed) * 2 > len(noticed)) or not noticed:
        return False
    return sum(_same(name, person, judged) for _, person, judged in pairs) * 100 >= _PERCENT * len(pairs)


def _person() -> dict:
    """The judgments of the answers that are there now."""
    person, answers = _read("person.json", {}), _read("answers.json", [])
    return {item["id"]: person[item["id"]] for item in answers if item["id"] in person}


def _verdicts(model: str) -> dict[str, Verdict]:
    """What a judge said with its present instructions."""
    stored = _read("judge.json", {}).get(model, {})
    if stored.get("fingerprint") != fingerprint():
        return {}
    return {key: Verdict.model_validate(verdict) for key, verdict in stored["verdicts"].items()}


def reliable_criteria() -> dict[str, set[str]]:
    """Per judge model that was compared with a person: the criteria that count."""
    person, found = _person(), {}
    for model in _read("judge.json", {}):
        verdicts = _verdicts(model)
        if len(person) >= NEEDED and person.keys() <= verdicts.keys():
            found[model] = {n for n in (*CHECKS, *SCORES) if is_reliable(n, _pairs(n, person, verdicts))}
    return found


def _show(model: str, person: dict, verdicts: dict[str, Verdict]) -> None:
    numbers = {item["id"]: number for number, item in enumerate(_read("answers.json", []), 1)}
    print(f"\n{model} and a person on {len(person)} answers\n")
    print(f"{'':15} {'agree':>8} {'accepted a bad one':>20} {'rejected a good one':>21}  counts in the verdict")
    disagreements = []
    for name in (*CHECKS, *SCORES):
        pairs = _pairs(name, person, verdicts)
        different = [pair for pair in pairs if not _same(name, *pair[1:])]
        if name in SCORES:
            accepted = sum(judged > given for _, given, judged in different)
            rejected = len(different) - accepted
        else:
            accepted = sum(given == "no" for _, given, _ in different)
            rejected = sum(judged == "no" for _, _, judged in different)
        agree = f"{len(pairs) - len(different)}/{len(pairs)}"
        print(f"{name:15} {agree:>8} {accepted:>20} {rejected:>21}  {'yes' if is_reliable(name, pairs) else 'NO'}")
        for key, given, judged in different:
            reason = getattr(verdicts[key], name).reason
            disagreements.append(f"answer {numbers[key]}, {name}: person {given}, judge {judged}. Judge: {reason}")
    print("\nDisagreements", *(disagreements or ["none"]), sep="\n  ")
    print(f"\n{len(person)} answers can show that a judge is wrong. They do not prove that it is always right.")


def compare_judge(settings: Settings, name: str | None) -> int:
    answers, person = _read("answers.json", []), _person()
    if len(person) < NEEDED:
        print(f"{len(person)} of {NEEDED} answers are judged by a person. Run: python -m evals review")
        return 1
    # One model and no backup, because each judge is compared on its own.
    model = judge_model(settings, name or judge_model(settings).models[0].model_name)
    limit = asyncio.Semaphore(_AT_ONCE)

    async def ask(item: dict) -> tuple[str, Verdict, str]:
        async with limit:
            return item["id"], *await judge(item["requirement"], item["conversation"], item["queries"], item["answer"], model)

    async def ask_all(items: list[dict]) -> list[tuple[str, Verdict, str] | BaseException]:
        return await asyncio.gather(*(ask(item) for item in items), return_exceptions=True)

    judged_by = model.models[0].model_name
    verdicts = _verdicts(judged_by)
    if not person.keys() <= verdicts.keys():
        results = asyncio.run(ask_all([item for item in answers if item["id"] not in verdicts]))
        if judged := [given for given in results if not isinstance(given, BaseException)]:
            judged_by = judged[0][2]  # as it is named in the results of a run
            verdicts = _verdicts(judged_by) | verdicts | {key: verdict for key, verdict, _ in judged}
            stored = {"fingerprint": fingerprint(), "verdicts": {key: v.model_dump() for key, v in verdicts.items()}}
            _write("judge.json", _read("judge.json", {}) | {judged_by: stored})
        if errors := [given for given in results if isinstance(given, BaseException)]:
            print(f"The judge did not answer for {len(errors)} of {len(answers)} answers ({type(errors[0]).__name__}).")
            print("The others are saved. Run the same command again to go on.")
            return 1
    _show(judged_by, person, verdicts)
    return 0
