"""Suggestions from ratings, through `Assistant.rate`."""

import pandas as pd
import pytest
from google.api_core import exceptions as api

from assistant.storage.store import _question_key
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
    assert not any(text in kept for text in ("Findingword", "98,765", "98765", "Resultwear", *SECRETS))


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
