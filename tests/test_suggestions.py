"""Suggestions from ratings, through `Assistant.rate`, and what a person decides about them."""

import os
import re
import sqlite3
import tomllib
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from google.api_core import exceptions as api

from assistant.golden import suggestions as decide
from assistant.golden.bucket import Bucket
from assistant.models import Suggestion
from assistant.storage.store import Store, _question_key
from evals import __main__ as evals
from tests.test_safety_flow import ATTACK, OFF_TOPIC
from tests.test_safety_flow import make as make_checked  # noqa: F401 (fixture)
from tests.test_service import ANSWER, HELLO, PRIVATE, QUERY, SECRETS, SQL, frame, make  # noqa: F401 (fixture)

SALES = "What were our sales in May?"


def run(sql):
    return ("run_query", {"sql": sql, "purpose": "Checking"})


def sql_of(year):
    return f"{SQL} WHERE EXTRACT(YEAR FROM created_at) = {year}"


@pytest.fixture
def chat(make, fake_runner):  # noqa: F811
    """`await chat(question, ...)` asks each question of a user and returns assistant, session and answer ids.

    Answer number n uses the query `sql_of(2020 + n)`.
    """

    async def ask(*questions, user="ceo"):
        fake_runner.results = [frame() for _ in questions]
        steps = [step for n in range(len(questions)) for step in (run(sql_of(2020 + n)), ANSWER)]
        assistant = make(*steps)
        session = assistant.start(user)
        return assistant, session, [(await assistant.send(session, text)).answer_id for text in questions]

    return ask


def suggestions(assistant):
    """All, in any status."""
    with assistant._store._connect() as conn:
        numbers = [row["id"] for row in conn.execute("SELECT id FROM suggestions ORDER BY id")]
    return [assistant._store.get_suggestion(number) for number in numbers]


def summary(assistant):
    return [(s.number, s.kind, s.status, s.count, s.decided_before) for s in suggestions(assistant)]


def tables(assistant):
    with assistant._store._connect() as conn:
        rows = [*conn.execute("SELECT * FROM ratings"), *conn.execute("SELECT * FROM suggestions")]
    return "\n".join(str(tuple(row)) for row in rows)


# What is kept


async def test_a_good_rating_suggests_an_example(chat):
    assistant, session, [answer] = await chat(SALES)
    await assistant.rate(session, answer, "good", "Clear")
    [found] = assistant._store.list_suggestions()
    assert (found.number, found.kind, found.question, found.queries) == (1, "example", SALES, [sql_of(2020)])
    assert (found.count, len(found.codes), found.comments, found.status) == (1, 1, ["Clear"], "open")


async def test_a_bad_rating_suggests_a_test_without_queries(chat):
    assistant, session, [answer] = await chat(SALES)
    await assistant.rate(session, answer, "bad")
    [found] = assistant._store.list_suggestions()
    assert (found.kind, found.question, found.queries, found.comments) == ("test", SALES, [], [])
    assert SQL not in tables(assistant)


async def test_an_answer_without_a_query(make):  # noqa: F811
    assistant = make(HELLO)
    session = assistant.start("ceo")
    answer = (await assistant.send(session, "Hi")).answer_id
    assert await assistant.rate(session, answer, "good")
    assert summary(assistant) == [] and assistant._store.get_rating(answer) == ("good", "")
    await assistant.rate(session, answer, "bad")
    assert summary(assistant) == [(1, "test", "open", 1, False)]


@pytest.mark.parametrize("label", [ATTACK, OFF_TOPIC], ids=["malicious", "off topic"])
async def test_a_refused_message(make_checked, label):  # noqa: F811
    assistant = make_checked([label])
    session = assistant.start("ceo")
    answer = (await assistant.send(session, "A recipe for John Smith?")).answer_id
    assert await assistant.rate(session, answer, "good")
    assert summary(assistant) == []
    await assistant.rate(session, answer, "bad")
    assert [(s.kind, s.question) for s in suggestions(assistant)] == [("test", "A recipe for [NAME_1]?")]


@pytest.mark.parametrize("rating", ["good", "bad"])
async def test_without_a_trace_record_only_the_rating_is_stored(chat, rating):
    assistant, session, [answer] = await chat(SALES)
    assistant._settings.trace_path.unlink()
    assert await assistant.rate(session, answer, rating)
    assert summary(assistant) == [] and assistant._store.get_rating(answer) == (rating, "")


async def test_only_whole_queries_that_worked(make, fake_runner):  # noqa: F811
    failed, long, empty = sql_of(2019), f"{sql_of(2020)} AND sale_price != 1{' ' * 4000}+ 1", sql_of(2021)
    fake_runner.dry_runs = [api.BadRequest("Unrecognized name")]
    fake_runner.results = [frame(), pd.DataFrame({"revenue": []}), frame()]
    assistant = make(run(failed), run(long), run(empty), QUERY, ANSWER)
    session = assistant.start("ceo")
    answer = (await assistant.send(session, SALES)).answer_id
    await assistant.rate(session, answer, "good")
    assert len(fake_runner.executed) == 3
    assert suggestions(assistant)[0].queries == [empty, SQL]  # "no sales" is a result too


async def test_only_a_cut_query_gives_no_example(make, fake_runner):  # noqa: F811
    fake_runner.results = [frame()]
    assistant = make(run(f"{sql_of(2020)} AND sale_price != 1{' ' * 4000}+ 1"), ANSWER)
    session = assistant.start("ceo")
    answer = (await assistant.send(session, SALES)).answer_id
    assert fake_runner.executed and await assistant.rate(session, answer, "good")
    assert summary(assistant) == []


async def test_nothing_of_the_answer_the_results_or_private_data_is_kept(make, fake_runner):  # noqa: F811
    fake_runner.results = [pd.DataFrame({"category": ["Resultwear"], "revenue": [98765.0]})] * 2
    reply = {"kind": "answer", "text": "Findingword: revenue was $98,765."}
    assistant = make(QUERY, reply, run(sql_of(2020)), reply)
    session = assistant.start("diesel_manager")
    for rating in ("good", "bad"):
        answer = (await assistant.send(session, PRIVATE)).answer_id
        assert await assistant.rate(session, answer, rating, "Ask jane.doe@example.com, not John Smith")
    kept = tables(assistant)
    assert "[NAME_1]" in kept and SQL in kept and len(suggestions(assistant)) == 2
    # Without the random IDs and the times, which can hold these digits by chance.
    kept = re.sub(r"\b[0-9a-f]{32}\b|\d{4}-\d\d-\d\dT[\d:.]+", "", kept)
    assert [text for text in ("Findingword", "98,765", "98765", "Resultwear", *SECRETS) if text in kept] == []


# The same question


async def test_three_ratings_of_one_question(chat):
    assistant, session, answers = await chat(SALES, "what were our sales in may", "What were our SALES, in May?!")
    for answer, comment in zip(answers, ("First", "", "Third")):
        await assistant.rate(session, answer, "good", comment)
    [found] = assistant._store.list_suggestions()
    assert (found.count, len(set(found.codes)), found.question, found.comments) == (3, 3, SALES, ["First", "Third"])
    assert found.queries == [sql_of(2022)]
    await assistant.rate(session, answers[2], None)
    [found] = assistant._store.list_suggestions()
    assert (found.count, found.queries, found.comments) == (2, [sql_of(2021)], ["First"])


async def test_another_brand_period_or_type_stays_separate(chat):
    questions = ("Diesel sales in May?", "Levi's sales in May?", "Diesel sales in June?", "Diesel sales in May")
    assistant, session, answers = await chat(*questions)
    for answer, rating in zip(answers, ("good", "good", "good", "bad")):
        await assistant.rate(session, answer, rating)
    assert [s.question for s in assistant._store.list_suggestions()] == list(questions)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Sales, in May?", "sales in  MAY"),
        ("“Top-5” products…", "top 5 products"),
        ("¿Ventas en ESPAÑA?", "ventas en espan\u0303a"),
        ("Продажи: май!", "продажи май"),
        ("売上は？", "売上は"),
        ("Sales in 2025.", "sales in 2025"),
    ],
)
def test_the_same_question(one, other):
    assert _question_key(one) == _question_key(other)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Over 2.5", "Over 25"),
        ("Over 2.5", "Over 2 5"),
        ("Up -5%", "Up 5%"),
        ("Up 5%", "Up 5"),
        ("Over -$5", "Over $5"),
        ("Over $5", "Over 5"),
        ("Over .5", "Over 5"),
        ("Over -.5", "Over .5"),
        ("Price > 5", "Price < 5"),
        ("Price != 5", "Price = 5"),
        ("From 2025-01-02", "From 2025 01 02"),
        ("Customer [NAME_1]", "Customer [NAME_2]"),
        ("H&M", "H M"),
        ("की", "का"),  # vowel signs are not letters
        ("?", "!"),
    ],
)
def test_different_questions(one, other):
    assert _question_key(one) != _question_key(other)


# Changing a rating


async def test_good_to_bad_and_back(chat):
    assistant, session, [answer] = await chat(SALES)
    for rating in ("good", "bad", "good"):
        await assistant.rate(session, answer, rating)
    assert summary(assistant) == [
        (1, "example", "withdrawn", 0, False),
        (2, "test", "withdrawn", 0, False),
        (3, "example", "open", 1, False),
    ]


async def test_a_suggestion_stays_open_until_its_last_rating_is_gone(chat):
    assistant, session, answers = await chat(SALES, SALES)
    for answer in answers:
        await assistant.rate(session, answer, "bad")
    await assistant.rate(session, answers[0], None)
    assert summary(assistant) == [(1, "test", "open", 1, False)]
    for _ in range(2):
        await assistant.rate(session, answers[1], None)
        assert summary(assistant) == [(1, "test", "withdrawn", 0, False)]
    assert assistant._store.list_suggestions() == []


@pytest.mark.parametrize("rating", ["good", "bad"])
async def test_the_same_choice_changes_only_the_comment(chat, rating):
    assistant, session, [answer] = await chat(SALES)
    await assistant.rate(session, answer, rating, "First")
    before = suggestions(assistant)
    await assistant.rate(session, answer, rating, "Second")
    assert suggestions(assistant) == [before[0].model_copy(update={"comments": ["Second"]})]
    assistant._store.close_suggestion(1, "approved")
    await assistant.rate(session, answer, rating)
    assert summary(assistant) == [(1, before[0].kind, "approved", 1, False)]
    assert suggestions(assistant)[0].comments == []


# After a decision


@pytest.mark.parametrize("decision", ["approved", "rejected"])
async def test_after_a_decision_only_a_bad_rating_suggests_again(chat, decision):
    assistant, session, answers = await chat(SALES, SALES, SALES, SALES)
    store = assistant._store
    await assistant.rate(session, answers[0], "good")
    await assistant.rate(session, answers[1], "bad")
    assert store.close_suggestion(1, decision) and store.close_suggestion(2, decision)
    assert store.list_suggestions() == []
    await assistant.rate(session, answers[2], "good")
    await assistant.rate(session, answers[3], "bad")
    assert summary(assistant) == [
        (1, "example", decision, 1, False),
        (2, "test", decision, 1, False),
        (3, "test", "open", 1, True),
    ]
    assert store.count_ratings() == {"good": 2, "bad": 2}


async def test_a_decided_suggestion_stays_when_its_rating_changes(chat):
    assistant, session, [answer] = await chat(SALES)
    await assistant.rate(session, answer, "good")
    assistant._store.close_suggestion(1, "approved")
    await assistant.rate(session, answer, "bad")
    assert summary(assistant) == [(1, "example", "approved", 0, False), (2, "test", "open", 1, False)]
    await assistant.rate(session, answer, None)
    assert [s.status for s in suggestions(assistant)] == ["approved", "withdrawn"]


async def test_only_an_open_suggestion_can_be_closed(chat):
    assistant, session, answers = await chat(SALES, "And in June?")
    store = assistant._store
    for answer in answers:
        await assistant.rate(session, answer, "good")
    await assistant.rate(session, answers[1], None)  # while a person reads it
    assert store.close_suggestion(1, "approved")
    for number in (1, 2, 3, 10**30):
        assert not store.close_suggestion(number, "rejected")
    assert [s.status for s in suggestions(assistant)] == ["approved", "withdrawn"]
    assert store.get_suggestion(3) is None and store.get_suggestion(10**30) is None


# Deciding

TRICKY = 'Is "Top\\new" \'\'\' or """ better?\r\n\tYes\x00\x7f\u202e, says [NAME_1] \\'
TRICKY_SQL = "SELECT '\\\\d+\\n' AS a, \"\"\"b\"\"\" AS b, r\'\'\'c\'\'\' AS c -- é\n\n  FROM users\r\nWHERE x = \"q\""
COMMENT = "Secretcomment: we sold 98765"
TRIOS = b"""# Kept as it is  \r
[[trio]] # also this
id = 'mine'
status = "draft\""""


@pytest.fixture
def bucket_file(tmp_path, settings, monkeypatch):
    """Files of our own instead of those of the project."""
    path = tmp_path / "trios.toml"
    path.write_bytes(TRIOS)
    monkeypatch.setattr(decide, "CASES_FILE", tmp_path / "cases" / "from_ratings.toml")
    decide.CASES_FILE.parent.mkdir()
    settings.trios_path = path
    settings.use_golden_bucket = True
    return path


@pytest.fixture
def suggest(settings, ceo):
    """Store with one suggestion per call, and the id of the rated answer."""
    store = Store(settings.database_path)

    def add(rating="good", question=SALES, queries=(SQL,)):
        chat_id = store.create_chat(ceo).chat_id
        answer = f"turn-{chat_id}"
        store.add_message(ceo.user_id, chat_id, answer, "assistant", "Findingword", can_rate=True)
        assert store.rate(ceo.user_id, answer, rating, COMMENT, f"CODE{chat_id}", question, list(queries))
        return answer

    return store, add


def files(folder):
    return {path: path.read_bytes() for path in Path(folder).rglob("*.toml*")}


def test_what_to_make_general():
    question = "Did Customer 123 and user IDs 4, 5 spend $1,200.50 or over 300 on Diesel in 2025?"
    query = (
        "SELECT SUM(sale_price) FROM order_items i WHERE i.user_id IN (77, 78) AND product_id = 9 "
        "AND brand = \"Levi's\" HAVING SUM(sale_price) > 5000 LIMIT 20"
    )
    found = decide.to_make_general(Suggestion(number=1, kind="example", question=question, queries=[query], count=1))
    assert found[0] == "Diesel" and "Levi" in found[1]
    assert found[2:4] == ["Customer 123", "user IDs 4, 5"]
    assert found[4:] == ["$1,200.50", "over 300", "user_id IN (77, 78", "sale_price) > 5000"]
    plain = Suggestion(number=1, kind="test", question="How many customers bought 2 items in May 2025?", count=1)
    assert decide.to_make_general(plain) == []


def test_an_approved_example_is_a_draft_that_is_not_used(suggest, bucket_file, settings):
    store, add = suggest
    add(question=TRICKY, queries=(TRICKY_SQL, SQL))
    bucket_file.chmod(0o640)
    assert str(bucket_file) in decide.approve(store, settings, 1)

    content = bucket_file.read_bytes()
    assert content.startswith(TRIOS)
    assert os.name == "nt" or bucket_file.stat().st_mode & 0o777 == 0o640  # Windows has no such rights
    mine, draft = tomllib.loads(content.decode())["trio"]
    assert mine == {"id": "mine", "status": "draft"}
    assert draft == {
        "id": "suggestion-1", "question": TRICKY, "also_asked": [], "definitions": [], "status": "draft",
        "author": "rating", "version": 1, "checked_on": date.today(), "sql": f"{TRICKY_SQL}\n;\n{SQL}\n", "report": "",
    }  # fmt: skip
    assert b"CODE1" in content and b"Secretcomment" not in content and b"Findingword" not in content
    assert "\u202e" not in content.decode()
    assert store.get_suggestion(1).status == "approved"
    bucket = Bucket(settings)
    assert (bucket._trios, bucket.problems, bucket.refused) == ([], [], [])
    assert [path.name for path in bucket_file.parent.glob("*.tmp")] == []


def test_the_draft_says_what_to_make_general(suggest, bucket_file, settings):
    store, add = suggest
    add(question="Diesel sales for customer\n12?")
    decide.approve(store, settings, 1)
    assert "# Make general: Diesel; customer 12\n" in bucket_file.read_text("utf-8")


def test_approved_tests_are_unfinished_cases(suggest, bucket_file, settings, monkeypatch):
    store, add = suggest
    add("bad", TRICKY)
    add("bad", "Another one?")
    decide.approve(store, settings, 1)
    first = decide.CASES_FILE.read_bytes()
    decide.approve(store, settings, 2)
    content = decide.CASES_FILE.read_bytes()
    assert content.startswith(first) and first.startswith(b"# Questions with a bad rating")
    assert b"Secretcomment" not in content and bucket_file.read_bytes() == TRIOS
    monkeypatch.setattr(evals, "CASES", decide.CASES_FILE.parent)
    assert evals.load("full") == []
    cases = evals.load("full", unfinished=True)
    assert [(case["id"], case["user"], case["turns"]) for case in cases] == [
        ("rating-1", "ceo", [TRICKY]), ("rating-2", "ceo", ["Another one?"]),
    ]  # fmt: skip
    assert "CODE1" in cases[0]["issue"]


def test_only_an_open_suggestion_can_be_decided(suggest, bucket_file, settings):
    store, add = suggest
    add()
    add("bad")
    decide.approve(store, settings, 1)
    decide.reject(store, 2)
    before = files(bucket_file.parent)
    for number, reason in ((1, "already approved"), (2, "already rejected"), (3, "no suggestion 3"), (10**30, "no sugg")):
        for call in (lambda n: decide.approve(store, settings, n), lambda n: decide.reject(store, n)):
            with pytest.raises(decide.SuggestionError, match=reason):
                call(number)
    assert files(bucket_file.parent) == before
    assert [store.get_suggestion(n).status for n in (1, 2)] == ["approved", "rejected"]


def _fail(error):
    def fail(*args, **kwargs):
        raise error

    return fail


@pytest.mark.parametrize("problem", ["not TOML", "not UTF-8", "missing", "read-only", "disk full", "same id"])
def test_a_file_that_cannot_be_changed(suggest, bucket_file, settings, monkeypatch, problem):
    store, add = suggest
    add()
    if problem == "missing":
        bucket_file.unlink()
    elif problem == "read-only":
        opened, refuse = Path.open, _fail(PermissionError())  # chmod would not stop root
        monkeypatch.setattr(Path, "open", lambda path, mode="r", *a, **k: (refuse if "+" in mode else opened)(path, mode, *a, **k))
    elif problem == "disk full":
        monkeypatch.setattr(Path, "replace", _fail(OSError("secret")))
    else:
        content = {"not TOML": b"[[trio]\n", "not UTF-8": b"# \xff\n", "same id": b'[[trio]]\nid = "suggestion-1"\n'}
        bucket_file.write_bytes(content[problem])
    before = files(bucket_file.parent)
    with pytest.raises(decide.SuggestionError) as raised:
        decide.approve(store, settings, 1)
    assert "secret" not in str(raised.value)
    assert files(bucket_file.parent) == before and store.get_suggestion(1).status == "open"


@pytest.mark.parametrize("rating", ["good", "bad"])
@pytest.mark.parametrize("problem", ["rating removed", "database"])
def test_nothing_stays_if_it_cannot_be_closed(suggest, bucket_file, settings, monkeypatch, rating, problem):
    store, add = suggest
    answer = add(rating)
    before, close = files(bucket_file.parent), store.close_suggestion

    def closing(number, status):
        assert files(bucket_file.parent) != before  # it is written first
        if problem == "database":
            raise sqlite3.OperationalError
        store.rate("ceo", answer, None)
        return close(number, status)

    monkeypatch.setattr(store, "close_suggestion", closing)
    with pytest.raises(sqlite3.Error if problem == "database" else decide.SuggestionError):
        decide.approve(store, settings, 1)
    assert files(bucket_file.parent) == before
    assert store.get_suggestion(1).status == ("open" if problem == "database" else "withdrawn")


def test_a_change_by_someone_else_is_not_lost(suggest, bucket_file, settings, monkeypatch):
    store, add = suggest
    add()
    build = decide._with_entry

    def slow(*args):
        bucket_file.write_bytes(TRIOS + b"\n# new")
        return build(*args)

    monkeypatch.setattr(decide, "_with_entry", slow)
    with pytest.raises(decide.SuggestionError, match="someone else"):
        decide.approve(store, settings, 1)
    assert bucket_file.read_bytes().endswith(b"# new") and store.get_suggestion(1).status == "open"
