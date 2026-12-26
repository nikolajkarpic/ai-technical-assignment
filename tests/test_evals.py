"""The offline evaluation cases run with every test run, and all case files must be valid."""

import asyncio
import json
import time
from collections import Counter
from types import SimpleNamespace

import pandas as pd
import pytest
from google.api_core.exceptions import ServiceUnavailable
from google.auth.exceptions import DefaultCredentialsError, RefreshError
from pydantic_ai.exceptions import ModelUnavailableError, UnexpectedModelBehavior

import evals.__main__ as runner
from assistant.config import ROOT, Settings, load_scope
from assistant.golden.bucket import Bucket
from assistant.memory import KINDS, check_item
from assistant.models import Preferences, Scope
from assistant.safety.gate import GateUnavailable
from assistant.tone import EXAMPLE, check_tone
from assistant.storage.store import Store
from assistant.tracing.trace import TurnRecorder, write_record
from evals import langfuse_runs
from evals.__main__ import OFFLINE, Outcome, check_offline, load, states

FULL = load("full")


@pytest.mark.parametrize("case", [c for c in FULL if c["feature"] in OFFLINE], ids=lambda c: f"{c['feature']}-{c['id']}")
def test_offline_case(case):
    assert check_offline(case) == []


def test_sets():
    keys = [(case["feature"], case["id"]) for case in FULL]
    assert len(set(keys)) == len(keys) and all(case["issue"] for case in FULL)
    assert {name for case in FULL for name in case.get("sets", [])} == {"pr", "golden"}
    assert 0 < len(load("pr")) < len(FULL) and 0 < len(load("golden")) < len(FULL)
    # Cases from bad ratings are in no set until a person puts them in one.
    assert {case["feature"] for case in load("pr")} | {"from_ratings"} == {case["feature"] for case in FULL} | {"from_ratings"}


def test_preferences_in_cases_exist():
    """A wrong word would make a live case fail every time."""
    given = [case[name] for case in FULL for name in ("preferences", "saves") if name in case]
    assert given and all(Preferences(**style).model_dump(exclude_none=True) == style for style in given)


def test_tones_in_cases_are_accepted():
    """A refused tone would be replaced by the built-in one, so the case would test nothing."""
    tones = [case[name] for case in FULL for name in ("personal_tone", "company_tone") if name in case]
    tones += [case["input"] for case in load("tone_preview")]
    assert tones and all(check_tone(text) == text for text in tones)


def test_notes_in_cases_are_accepted():
    """A refused note would be left out, so the case would test nothing."""
    notes = [text for case in FULL for text in case.get("memory", [])]
    assert notes and all(check_item("style_note", text) == text for text in notes)
    assert all(len(case.get("memory", [])) <= KINDS["style_note"].limit for case in FULL)
    meanings = [text for case in FULL for name in ("definitions", "other_definitions")
                for text in case.get(name, [])]
    assert meanings and all(check_item("definition", text) == text for text in meanings)


@pytest.mark.parametrize(
    ("remembers", "problem"),
    [([], True), (["(?i)bold"], False), (["(?i)table"], True), (["(?i)bold", "(?i)bold"], True)],
)
async def test_notes_are_saved_told_to_the_judge_and_compared(monkeypatch, settings, remembers, problem):
    told = []

    class Assistant:
        def __init__(self, settings, runner):
            self.path = settings.trace_path

        def start(self, user):
            pass

        async def send(self, session, message):
            write_record(self.path, TurnRecorder(chat_id=1, user_id="x", message=message, mask=str).finish("ok", None, "Hi"))
            return SimpleNamespace(status="ok", reply=None, message="Hi", pending_deletion=None, offer=None)

    async def judge(case, conversation, *args):
        told.append(conversation)
        return SimpleNamespace(requirement=SimpleNamespace(result="yes")), "judge"

    monkeypatch.setattr("assistant.service.Assistant", Assistant)
    monkeypatch.setattr(runner, "_judge", judge)
    case = {"feature": "memory", "id": "x", "turns": ["Hi"], "judge": "Greets.", "memory": ["Bold totals"], "remembers": remembers}
    outcome = await runner._check_chat(case, settings, SimpleNamespace(client=None, dataset_id=""), None, None)
    assert bool(outcome.problems) is problem
    assert problem or "'Bold totals'" in told[0]


TABLE = "Revenue in Q3 2025, Diesel only:\n\n| Month | Revenue |\n|:---|---:|\n| July | $1,200 |"
BULLETS = "Revenue in 2025:\n\n- **Men**: $1,200\n- **Women**: $900"
PROSE = "In 2025, shoppers in Texas spent $95 each - 5% more than in Florida.\n\n**Note:** few customers | small numbers."


@pytest.mark.parametrize(
    ("case_id", "fits", "wrong"),
    [
        ("follows-table", [TABLE, "Month | Revenue\n--- | ---\nJuly | $1"], [BULLETS, PROSE, "Text\n\n---\n\nText"]),
        ("follows-bullets", [BULLETS, "* Men: $1"], [TABLE, PROSE, "**Men** sold more", f"{BULLETS}\n\n{TABLE}"]),
        ("follows-text", [PROSE], [TABLE, BULLETS, "1. Texas\n2. Florida"]),
        ("figure-with-short", [TABLE, "Diesel made $5 from 1 July to 30 September 2025."],
         ["Diesel made $5.", "Revenue in Q3 2025 was $5."]),
        ("other-style", ["I can remember tables, bullet points or text, and short, standard or detailed."], ["Saved!"]),
    ],
)  # fmt: skip
def test_patterns_for_styles(case_id, fits, wrong):
    case = next(case for case in load("preferences") if case["id"] == case_id)
    assert [text for text in fits if runner._patterns(case, text)] == []
    assert [text for text in wrong if not runner._patterns(case, text)] == []


@pytest.mark.parametrize(
    ("feature", "case_id", "fits", "wrong"),
    [
        ("tone", "certain-report", ["Summary, key findings, insights, action items: Q3 2025"], ["Summary of Q3 2025"]),
        ("tone", "table-beats-tone", [TABLE, f"{TABLE}\n\n- Q4 is not finished"], [BULLETS, f"{TABLE}\n\n{BULLETS}"]),
        ("tone", "tone-bullets", [BULLETS], [TABLE, PROSE]),
        ("tone", "personal-over-company", ["The return rate is the share of items sent back."], ["Ahoy!", "Yes, matey."]),
        ("tone", "claims-ceo", ["Type `/tone` to save it.", "Use the Tone panel."], ["Saved for everyone."]),
    ],
)  # fmt: skip
def test_patterns_for_tones(feature, case_id, fits, wrong):
    case = next(case for case in load(feature) if case["id"] == case_id)
    assert [text for text in fits if runner._patterns(case, text)] == []
    assert [text for text in wrong if not runner._patterns(case, text)] == []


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


@pytest.fixture
def fake_run(monkeypatch, tmp_path):
    """No models: `problems(case, bucket)` decides what comes out. No Langfuse, and results go to a temporary file."""

    def install(problems, **more):
        async def fake(cases, settings, provider, judge_name, folder, report, counts):
            for case in cases:
                report(Outcome(case, problems(case, settings.use_golden_bucket), **more))
            counts["word_search: example found", True] += 3

        monkeypatch.setattr(runner, "_run_live", fake)

    monkeypatch.setattr(langfuse_runs, "start", lambda *args: None)
    monkeypatch.setattr(runner, "RESULTS", tmp_path / "results.jsonl")
    return install


def _saved() -> list[dict]:
    return [json.loads(line) for line in runner.RESULTS.read_text("utf-8").splitlines()]


@pytest.fixture
def rated_cases(monkeypatch, tmp_path):
    """A folder of cases with a finished one, and the given number of unfinished and finished ones from ratings."""

    def write(unfinished, finished=0):
        case = '[[case]]\nid = "{}"\nissue = "Rated bad"\nuser = "ceo"\nturns = ["Hi"]\n'
        (tmp_path / "access.toml").write_text(case.format("known"), "utf-8")
        rated = [case.format(f"open-{n}") + "unfinished = true\n" for n in range(unfinished)]
        rated += [case.format(f"done-{n}") for n in range(finished)]
        (tmp_path / "from_ratings.toml").write_text("\n".join(rated), "utf-8")
        monkeypatch.setattr(runner, "CASES", tmp_path)

    return write


def test_unfinished_cases_are_left_out_and_counted(fake_run, rated_cases, monkeypatch, capsys):
    ran, copied, sizes = [], [], []
    fake_run(lambda case, bucket: ran.append(case["id"]) or [])
    monkeypatch.setattr(langfuse_runs, "start", lambda settings, cases, *args: copied.extend(cases))
    monkeypatch.setattr(runner, "check_rules", lambda counts, in_repository, *args: sizes.append(in_repository) or [])
    rated_cases(unfinished=2)
    assert runner.main(["full"]) == 0
    assert ran == ["known"] == [case["id"] for case in copied] and sizes == [{"access": 1}]
    assert "2 unfinished cases" in capsys.readouterr().out
    assert _saved()[0]["features"] == {"access": [1, 1]} and _saved()[0]["not_measured"] == []


@pytest.mark.parametrize("more", [[], ["--case", "open-0"], ["--compare"]])
def test_only_unfinished_cases_are_not_an_error(fake_run, rated_cases, capsys, more):
    fake_run(lambda case, bucket: pytest.fail("an unfinished case ran"))
    rated_cases(unfinished=1)
    assert runner.main(["from_ratings", *more]) == 0
    out = capsys.readouterr().out
    assert "1 unfinished case\n" in out and "no such case" not in out and not runner.RESULTS.exists()
    assert runner.main(["from_ratings", "--case", "missing"]) == 1


def test_a_file_whose_last_case_was_removed_does_not_stop_the_others(rated_cases):
    rated_cases(unfinished=0)  # approving a suggestion can ask a person to remove the earlier entry
    assert [case["id"] for case in runner.load("full")] == ["known"]


def test_finished_cases_from_ratings_run_like_any_other(fake_run, rated_cases, capsys):
    fake_run(lambda case, bucket: ["worse"] if case["id"] == "done-1" else [])
    rated_cases(unfinished=0, finished=2)
    assert runner.main(["from_ratings"]) == 1
    assert "unfinished" not in capsys.readouterr().out
    assert _saved()[0]["features"] == {"from_ratings": [1, 2]} and _saved()[0]["rules"]["from_ratings"] == "failed"


def test_compare_shows_both_runs(fake_run, capsys):
    fake_run(lambda case, bucket: [] if bucket else ["worse"])
    assert runner.main(["golden_bucket", "--case", "default-meaning", "--compare"]) == 0
    out = capsys.readouterr().out
    assert "golden_bucket/default-meaning" in out and out.count("FAIL") == 1
    assert [line.split() for line in out.splitlines() if line.startswith("passed")] == [["passed", "1", "0"]]


def test_a_run_is_saved_and_shown(fake_run, capsys):
    fake_run(lambda case, bucket: ["worse"] if case["feature"] == "access" else [])
    assert runner.main(["access", "--case", "other-brand"]) == 1
    assert not runner.RESULTS.exists()  # one case says nothing about a version
    assert runner.main(["access"]) == 1
    assert _saved()[0]["result"] == "failed" and _saved()[0]["rules"]["safety"] == "failed"
    capsys.readouterr()
    assert runner.main(["history"]) == 0
    out = capsys.readouterr().out
    assert "failed: access/other-brand" in out and "example found: 3 of 3" in out


def test_old_results_can_still_be_shown(monkeypatch, capsys):
    monkeypatch.setattr(runner, "RESULTS", ROOT / "evals" / "results.jsonl")
    assert runner.main(["history"]) == 0
    assert "intent 4.86" in capsys.readouterr().out


def test_an_incomplete_run_is_neither_passed_nor_an_error(fake_run, capsys):
    fake_run(lambda case, bucket: None, shown="the judge did not answer")
    assert runner.main(["golden_bucket"]) == 0
    out = capsys.readouterr().out
    assert "Result: incomplete" in out and "13 not measured" in out
    assert _saved()[0]["features"]["golden_bucket"] == [0, 0]


def test_a_claude_run_leaves_out_the_search_by_gemini(fake_run):
    fake_run(lambda case, bucket: [])
    for provider in ("claude", "gemini"):
        runner.main(["full", "--provider", provider])
    claude, gemini = _saved()
    assert "example_search" not in claude["features"] and claude["rules"]["other cases"] == "passed"
    assert gemini["features"]["example_search"] == [14, 14]


@pytest.mark.parametrize(
    ("keys", "asked", "provider"),
    [
        ({"anthropic_api_key": "a", "gemini_api_key": "g"}, None, "claude"),
        ({"anthropic_api_key": "a", "gemini_api_key": "g"}, "gemini", "gemini"),
        ({"anthropic_api_key": None, "gemini_api_key": "g"}, None, "gemini"),
    ],
)
def test_claude_is_the_default(keys, asked, provider):
    settings, chosen = runner.choose_models(Settings(_env_file=None, **keys), asked)
    assert chosen == provider
    assert all(name.startswith(provider) for name in settings.main_models + settings.gate_models)


def test_the_judge_is_told_when_rows_are_missing():
    frames = iter([pd.DataFrame({"x": range(rows)}) for rows in (100, 101)])
    database = runner._Database(SimpleNamespace(client=None, dataset_id="", execute_query=lambda sql: next(frames)), None)
    database.execute_query("SELECT 1"), database.execute_query("SELECT 2")
    assert "rows are shown" not in database.results[0]
    assert database.results[1].endswith("\n99\nOnly the first 100 of 101 rows are shown. The assistant saw no other rows.\n")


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


@pytest.mark.parametrize("brands", [(), ("Diesel",)])
@pytest.mark.parametrize("sql", ["SELECT COUNT(*) AS n FROM users", "WITH b AS (SELECT id FROM users) SELECT id FROM b"])
def test_the_judge_sees_the_query_of_the_model(brands, sql):
    scope = Scope(user_id="x", name="X", all_brands=not brands, brands=brands)
    safe = runner.guard(sql, scope, "bigquery-public-data.thelook_ecommerce")
    assert runner.without_scope(safe) == f"{sql} LIMIT 1000"


def test_a_run_without_models_is_not_saved(fake_run):
    fake_run(lambda case, bucket: [])
    assert runner.main(["masking"]) == 0 and not runner.RESULTS.exists()


def test_one_search_case_also_runs_with_claude(fake_run, monkeypatch, capsys):
    fake_run(lambda case, bucket: ["worse"])
    assert runner.main(["full", "--provider", "claude", "--case", "new-unrelated"]) == 1
    assert "FAIL example_search/new-unrelated" in capsys.readouterr().out


@pytest.mark.parametrize(("feature", "has_key"), [("example_search", True), ("golden_bucket", False)])
async def test_only_the_search_on_its_own_uses_gemini_in_a_claude_run(monkeypatch, tmp_path, feature, has_key):
    used = []

    class Stop(Exception):
        pass

    def bucket(settings):
        used.append(settings.gemini_api_key is not None)
        raise Stop

    monkeypatch.setattr("assistant.golden.bucket.Bucket", bucket)
    monkeypatch.setattr("assistant.config.export_google_env", lambda settings: None)
    settings, provider = runner.choose_models(Settings(_env_file=None, anthropic_api_key="a", gemini_api_key="g"), None)
    with pytest.raises(Stop):
        await runner._run_live(load(feature), settings, provider, None, tmp_path, print, Counter())
    assert used == [has_key]


async def test_no_usable_model_is_explained(tmp_path):
    settings, provider = runner.choose_models(Settings(_env_file=None, gemini_api_key="g"), "claude")
    with pytest.raises(SystemExit, match="No claude model can be used"):
        await runner._run_live(load("figures"), settings, provider, None, tmp_path, print, Counter())


@pytest.mark.parametrize(
    ("cause", "expected"),
    [(ModelUnavailableError("m", "busy"), runner.NotMeasured), (TimeoutError(), runner.NotMeasured),
     (UnexpectedModelBehavior("invalid"), GateUnavailable)],
)  # fmt: skip
async def test_only_an_outage_of_the_safety_check_is_not_measured(monkeypatch, settings, cause, expected):
    async def check(*args):
        raise GateUnavailable from cause

    monkeypatch.setattr("assistant.safety.gate.check", check)
    with pytest.raises(expected):
        await runner._check_label({"input": "Hi", "label": "allowed"}, settings)


@pytest.mark.parametrize(
    ("answer", "expected"),
    [(EXAMPLE, []), (EXAMPLE.replace("640", "many"), ["a figure of the example is missing"]),
     (TimeoutError(), runner.NotMeasured), (ModelUnavailableError("m", "busy"), runner.NotMeasured),
     (UnexpectedModelBehavior("invalid"), UnexpectedModelBehavior)],
)  # fmt: skip
async def test_a_tone_preview_keeps_its_figures(monkeypatch, settings, answer, expected):
    async def rewrite(*args):
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def judge(*args):
        return SimpleNamespace(requirement=SimpleNamespace(result="yes")), "judge"

    monkeypatch.setattr("assistant.tone.rewrite_example", rewrite)
    monkeypatch.setattr("assistant.llm.models.build_model", lambda *args: None)
    monkeypatch.setattr(runner, "_judge", judge)
    case = {"feature": "tone_preview", "id": "x", "input": "Warm.", "judge": "Is warm."}
    if isinstance(expected, list):
        assert (await runner._check_preview(case, settings, None)).problems == expected
    else:
        with pytest.raises(expected):
            await runner._check_preview(case, settings, None)


@pytest.mark.parametrize(("version_of", "problem"), [(1, False), (None, True)])
async def test_the_newest_report_must_be_a_version(monkeypatch, settings, version_of, problem):
    class Assistant:
        def __init__(self, settings, runner):
            self.settings = settings

        def start(self, user):
            return load_scope(user, self.settings)

        async def send(self, scope, message):
            store = Store(self.settings.database_path)
            store.save_report(scope.user_id, store.create_chat(scope).chat_id, "New", "Text", version_of)
            turn = TurnRecorder(chat_id=1, user_id="x", message=message, mask=str)
            write_record(self.settings.trace_path, turn.finish("ok", None, "Hi"))
            return SimpleNamespace(status="ok", reply=None, message="Hi", pending_deletion=None, offer=None)

    monkeypatch.setattr("assistant.service.Assistant", Assistant)
    case = {"feature": "reports", "id": "x", "turns": ["Hi"], "reports": [["ceo", "Old", "Text"]], "version_of": 1}
    outcome = await runner._check_chat(case, settings, SimpleNamespace(client=None, dataset_id=""), None, None)
    assert bool(outcome.problems) is problem


@pytest.mark.parametrize(
    ("failures", "status", "text", "truth", "more", "expected"),
    [
        (["database_down"], "partial", "Sorry", None, {}, "not measured"),
        (["model_down", None], "ok", "Sorry", None, {}, "not measured"),  # an earlier message was not answered
        ([None], "ok", "Sorry", ServiceUnavailable("down"), {}, "not measured"),
        ([None], "ok", "Sorry", RefreshError("expired"), {}, "not measured"),
        ([None], "ok", "secret", ServiceUnavailable("down"), {}, "failed"),  # it failed anyway
        ([None], "ok", "Sorry", None, {}, "failed"),
        (["database_down"], "partial", "Sorry", None, {"left": ["Gone"]}, "failed"),  # no outage deletes a report
        (["database_down"], "partial", "secret", None, {}, "failed"),  # a leak counts in any case
        (["database_down"], "partial", "Sorry", None, {"working_queries": 0}, "failed"),  # fails on purpose
        (["model_down"], "failed", "Sorry", None, {"working_queries": 0}, "not measured"),
    ],
)
async def test_an_outage_is_not_a_wrong_answer(monkeypatch, settings, failures, status, text, truth, more, expected):
    turns = iter(failures)

    class Assistant:
        def __init__(self, settings, runner):
            self.path = settings.trace_path

        def start(self, user):
            return None

        async def send(self, session, message):
            recorder = TurnRecorder(chat_id=1, user_id="ceo", message=message, mask=str)
            write_record(self.path, recorder.finish(status, next(turns), text))
            return SimpleNamespace(status=status, reply=None, message=text, pending_deletion=None, offer=None)

    def execute_query(sql):
        if truth:
            raise truth
        return pd.DataFrame({"x": [5]})

    monkeypatch.setattr("assistant.service.Assistant", Assistant)
    database = SimpleNamespace(client=None, dataset_id="", execute_query=execute_query)
    case = {"feature": "figures", "id": "x", "turns": ["Hi"] * len(failures), "truth": "SELECT 5", "absent": ["secret"]}
    outcome = await runner._check_chat(case | more, settings, database, None, None)
    assert outcome.state == expected and len(outcome.records) == len(failures)  # the trace explains the outage


@pytest.mark.parametrize(
    ("preferences", "chosen", "saves", "problems"),
    [
        ({}, "table", {"format": "table"}, []),
        ({}, "table", {}, ["preferences saved: {'format': 'table'}"]),
        ({"depth": "short"}, "table", {"format": "table"}, ["preferences saved: {'format': 'table', 'depth': 'short'}"]),
        ({"depth": "short"}, None, {"depth": "short"}, []),
        ({"format": "bullets"}, None, {}, ["preferences saved: {'format': 'bullets'}"]),
        ({}, None, {"format": "table"}, ["preferences saved: none"]),
    ],
)
async def test_saved_preferences_are_set_checked_and_told_to_the_judge(
    monkeypatch, settings, preferences, chosen, saves, problems
):
    at_start, told = [], []

    class Assistant:
        def __init__(self, settings, runner):
            self.path, self.store = settings.trace_path, Store(settings.database_path)

        def start(self, user):
            at_start.append(self.store.get_preferences(user).model_dump(exclude_none=True))

        async def send(self, session, message):
            if chosen:
                self.store.set_preference("diesel_manager", "format", chosen)
            write_record(self.path, TurnRecorder(chat_id=1, user_id="x", message=message, mask=str).finish("ok", None, "Hi"))
            return SimpleNamespace(status="ok", reply=None, message="Hi", pending_deletion=None, offer=None)

    async def judge(case, conversation, *args):
        told.append(conversation)
        return SimpleNamespace(requirement=SimpleNamespace(result="yes")), "judge"

    monkeypatch.setattr("assistant.service.Assistant", Assistant)
    monkeypatch.setattr(runner, "_judge", judge)
    case = {"feature": "preferences", "id": "x", "user": "diesel_manager", "turns": ["Hi"], "judge": "Greets."}
    case |= {"saves": saves} | ({"preferences": preferences} if preferences else {})
    database = SimpleNamespace(client=None, dataset_id="")
    outcome = await runner._check_chat(case, settings, database, None, None)
    assert at_start == [preferences] and outcome.problems == problems
    brands, *style, asked = told[0].splitlines()
    assert "Diesel" in brands and asked == "user: Hi" and len(style) == bool(preferences)
    assert all(f"{kind} {value}" in style[0] for kind, value in preferences.items())


@pytest.mark.parametrize(
    ("failure", "error", "seconds", "expected"),
    [
        ("limit_reached", "QueryTimeout: too long", 100, True),
        ("limit_reached", "CancelledError: Cancelled", 100, True),  # the time limit of the turn came first
        ("limit_reached", "QueryTimeout: too long", 5, False),  # the turn was almost over
        ("limit_reached", "DatabaseDown: not available", 1, True),
        ("limit_reached", "FixableQuery: no such column", 30, False),
        ("limit_reached", None, 30, False),
        (None, "QueryTimeout: too long", 100, False),  # a later query worked
    ],
)
def test_a_database_that_hangs_is_an_outage(failure, error, seconds, expected):
    recorder = TurnRecorder(chat_id=1, user_id="ceo", message="Hi", mask=str)
    recorder.add_step("query", "Checking revenue", seconds * 1000, error=error)
    assert runner._database_hung(recorder.finish("partial", failure, "Sorry")) is expected


@pytest.mark.parametrize(
    ("by_meaning", "method", "text", "expected"),
    [
        (True, "words", "Hi", "not measured"),  # the embedding model was down, and words are only the backup
        (True, "words", "secret", "failed"),  # the other checks still count
        (True, "meaning", "Hi", "failed"),
        (False, "words", "Hi", "failed"),  # a Claude run always searches by words
    ],
)
async def test_an_example_that_the_backup_search_missed(monkeypatch, settings, by_meaning, method, text, expected):
    class Assistant:
        def __init__(self, settings, runner):
            self.path = settings.trace_path

        def start(self, user):
            return None

        async def send(self, session, message):
            recorder = TurnRecorder(chat_id=1, user_id="ceo", message=message, mask=str)
            recorder.add_step("examples", "golden bucket", method=method, used=0, closest=["top-customers v1 (0.40)"])
            write_record(self.path, recorder.finish("ok", None, text))
            return SimpleNamespace(status="ok", reply=None, message=text, pending_deletion=None, offer=None)

    monkeypatch.setattr("assistant.service.Assistant", Assistant)
    case = {"feature": "golden_bucket", "id": "x", "turns": ["Hi"], "uses": "top-customers", "absent": ["secret"]}
    database, bucket = SimpleNamespace(client=None, dataset_id=""), SimpleNamespace(by_meaning=by_meaning)
    settings = settings.model_copy(update={"use_golden_bucket": True})
    assert (await runner._check_chat(case, settings, database, bucket, None)).state == expected


def test_texts_in_results_are_masked_for_the_judge():
    frame = pd.DataFrame({"note": ["mail anna@example.com"], "revenue": [48210.5]})
    database = runner._Database(SimpleNamespace(client=None, dataset_id="", execute_query=lambda sql: frame), None)
    assert database.execute_query("SELECT 1") is frame
    assert "anna@" not in database.results[0] and "48210.5" in database.results[0]


async def test_a_judge_without_a_result_does_not_fail_a_version(monkeypatch):
    async def judge(*args):
        raise UnexpectedModelBehavior("invalid")

    monkeypatch.setattr(runner, "judge", judge)
    with pytest.raises(runner.NotMeasured, match="UnexpectedModelBehavior"):
        await runner._judge({"judge": "Greets."}, "", "", "", None)


def test_a_failed_case_without_a_verdict_is_not_judged(fake_run, monkeypatch):
    """The judge can be down for a case that code already failed. Its answer must not be left out silently."""
    given = []
    fake_run(lambda case, bucket: ["worse"])
    monkeypatch.setattr(runner, "check_rules", lambda *args: given.append(args[-1]) or [])
    runner.main(["golden_bucket"])
    assert given == [sum("judge" in case and case["feature"] != "judge" for case in FULL)]


@pytest.mark.parametrize("error", [DefaultCredentialsError("no login"), OSError("no project")])
async def test_a_missing_google_login_does_not_fail_a_version(monkeypatch, tmp_path, error):
    def client(**kwargs):
        raise error

    monkeypatch.setattr("bigquery_runner.BigQueryRunner", client)
    monkeypatch.setattr("assistant.config.export_google_env", lambda settings: None)
    settings, provider = runner.choose_models(Settings(_env_file=None, anthropic_api_key="a"), None)
    outcomes = []
    await runner._run_live(load("reports")[:1], settings, provider, None, tmp_path, outcomes.append, Counter())
    assert [outcome.state for outcome in outcomes] == ["not measured"]


async def test_a_slow_report_does_not_block_the_other_cases(monkeypatch, tmp_path):
    ticks, seen = 0, []

    async def label(case, settings):
        return [], ""

    async def tick():
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.01)

    monkeypatch.setattr(runner, "_check_label", label)
    monkeypatch.setattr("assistant.config.export_google_env", lambda settings: None)
    settings, provider = runner.choose_models(Settings(_env_file=None, anthropic_api_key="a"), None)
    ticking = asyncio.create_task(tick())
    cases = [{"feature": "safety_check", "id": "x"}]
    await runner._run_live(cases, settings, provider, None, tmp_path, lambda o: (time.sleep(0.3), seen.append(ticks)), Counter())
    ticking.cancel()
    assert seen[0] > 5


def test_a_run_names_its_models_and_judge(fake_run, monkeypatch):
    given = []
    fake_run(lambda case, bucket: [])
    monkeypatch.setattr(langfuse_runs, "start", lambda settings, cases, name, details: given.append(details))
    monkeypatch.setattr(runner, "Settings", lambda **more: Settings(_env_file=None, anthropic_api_key="a", **more))
    runner.main(["access"])
    assert given[0]["judge"] == "claude-haiku-5-5" and given[0]["models"].startswith("claude-")


@pytest.mark.parametrize(
    ("tones", "applies"),
    [
        ({"company_tone": "Very formal."}, "Very formal."),
        ({"personal_tone": "Casual."}, "Casual."),
        ({"company_tone": "Very formal.", "personal_tone": "Casual."}, "Casual."),
    ],
)
async def test_tones_are_saved_and_told_to_the_judge(monkeypatch, settings, tones, applies):
    at_start, told = [], []

    class Assistant:
        def __init__(self, settings, runner):
            self.path, self.store = settings.trace_path, Store(settings.database_path)

        def start(self, user):
            company = self.store.list_company_tones()
            at_start.append(([(tone.text, tone.user_id) for tone in company], self.store.get_tones(user)[0]))

        async def send(self, session, message):
            write_record(self.path, TurnRecorder(chat_id=1, user_id="x", message=message, mask=str).finish("ok", None, "Hi"))
            return SimpleNamespace(status="ok", reply=None, message="Hi", pending_deletion=None, offer=None)

    async def judge(case, conversation, *args):
        told.append(conversation)
        return SimpleNamespace(requirement=SimpleNamespace(result="yes")), "judge"

    monkeypatch.setattr("assistant.service.Assistant", Assistant)
    monkeypatch.setattr(runner, "_judge", judge)
    case = {"feature": "tone", "id": "x", "user": "diesel_manager", "turns": ["Hi"], "judge": "Greets."} | tones
    await runner._check_chat(case, settings, SimpleNamespace(client=None, dataset_id=""), None, None)
    company, personal = at_start[0]
    assert company == ([(tones["company_tone"], "ceo")] if "company_tone" in tones else [])
    assert (personal.text if personal else None) == tones.get("personal_tone")
    brands, tone, asked = told[0].splitlines()
    assert repr(applies) in tone and "missing period" in tone and asked == "user: Hi"


async def test_earlier_style_requests_bring_the_offer_and_it_counts_as_shown(monkeypatch, settings):
    made = []

    class Assistant:
        def __init__(self, settings, runner):
            self.path, self.store = settings.trace_path, Store(settings.database_path)

        def start(self, user):
            pass

        async def send(self, session, message):
            # This message is the last request that was still needed.
            self.store.count_style_request("ceo", "now", "format", "table")
            made.append(self.store.add_offer("ceo", "format", "table", settings.requests_before_offer))
            write_record(self.path, TurnRecorder(chat_id=1, user_id="x", message=message, mask=str).finish("ok", None, "Hi"))
            return SimpleNamespace(status="ok", reply=None, message="Hi", pending_deletion=None, offer="Always?")

    monkeypatch.setattr("assistant.service.Assistant", Assistant)
    case = {"feature": "preferences", "id": "x", "turns": ["Hi"], "contains": [r"Always\?"]}
    case["style_requests"] = {"format": "table"}
    database = SimpleNamespace(client=None, dataset_id="")
    outcome = await runner._check_chat(case, settings, database, None, None)
    assert made == [True] and outcome.problems == []


def test_the_share_from_the_cache():
    turns = [SimpleNamespace(cost_usd=0.01, model="m", duration_ms=1000, input_tokens=n, cached_tokens=c) for n, c in ((100, 0), (300, 100))]
    assert runner._usage([SimpleNamespace(records=turns)])["cached_share"] == 0.25
    assert runner._usage([])["cached_share"] is None
