"""The command line: /good and /bad, with a fake Assistant."""

import sqlite3

import pytest

from assistant.models import PendingDeletion, Reply, ReportInfo, TurnResult
from tests.test_cli import ok, run  # noqa: F401  (`run` is a fixture)
from tests.test_cli_history import WHEN, Chats, chat

NOTHING = "There is no answer to rate."


class Rater(Chats):
    def __init__(self, settings, *results, **kwargs):
        super().__init__(settings, *results, **kwargs)
        self.rated, self.fails = [], []

    async def rate(self, session, answer_id, rating, comment=""):
        if self.fails:
            raise self.fails.pop(0)
        self.rated.append((answer_id, rating, comment))
        return True


def answer(answer_id="a1", **fields):
    result = ok(**fields)
    result.answer_id = answer_id
    return result


def test_rate_and_change_the_last_answer(run, settings):
    fake = Rater(settings, answer("a1"), answer("a2"))
    lines = ("one", "two", "/good", "/help", "/chats", "/BAD the  period is [red]wrong", "/bad")
    _, out, fake = run(*lines, fake=fake)
    assert fake.rated == [("a2", "good", ""), ("a2", "bad", "the  period is [red]wrong"), ("a2", "bad", "")]
    assert out.count("Thank you") == 3 and out.count("A comment helps") == 1
    assert "/good [comment]" in out and "/bad [comment]" in out and fake.sent == ["one", "two"]


@pytest.mark.parametrize(
    "after",
    [
        TurnResult(status="ok", reply=Reply(kind="question", text="Which?")),
        TurnResult(status="failed", message="Not available.", code="K7M2QX"),
        TurnResult(status="stopped", message="Stopped.", code="K7M2QX"),
        TurnResult(
            status="awaiting_confirmation",
            pending_deletion=PendingDeletion(
                request_id=1, reports=[ReportInfo(report_id=1, title="Returns", created_at=WHEN)], needs_number=False
            ),
        ),
    ],
    ids=["question", "failed", "stopped", "deletion"],
)
def test_an_older_answer_is_never_rated(run, settings, after):
    fake = Rater(settings, answer(), after)
    fake.stop = lambda session: True
    _, out, fake = run("one", "two", "/good", fake=fake)
    assert NOTHING in out and fake.rated == []


@pytest.mark.parametrize("lines", [(), ("one", "/open 7"), ("one", "/switch", "3")], ids=["start", "open", "switch"])
def test_nothing_to_rate(run, settings, lines):
    fake = Rater(settings, answer(), chats=[chat(7, "Returns")])
    _, out, fake = run(*lines, "/good nice", fake=fake)
    assert NOTHING in out and fake.rated == [] and "Thank you" not in out


@pytest.mark.parametrize(
    "error, text",
    [(ValueError("secret"), "too long"), (sqlite3.OperationalError("secret"), "could not be saved")],
)
def test_a_rating_that_fails_does_not_end_the_chat(run, settings, error, text):
    fake = Rater(settings, answer(), answer("a2"))
    fake.fails = [error]
    _, out, fake = run("one", "/bad x", "/good", "two", fake=fake)
    assert text in out and "secret" not in out and fake.rated == [("a1", "good", "")] and fake.sent == ["one", "two"]
