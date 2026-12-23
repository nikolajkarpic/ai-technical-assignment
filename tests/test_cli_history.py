"""The command line: /chats and /open, with a fake Assistant."""

from datetime import datetime

import pytest

from assistant.models import ChatInfo, Reply, TurnResult
from assistant.storage.store import Message
from tests.test_cli import Fake, ok, run  # noqa: F401  (`run` is a fixture)

WHEN = datetime(2026, 3, 5, 9, 30)


def message(role, text):
    return Message(role=role, text=text, status="ok", created_at=WHEN)


class Chats(Fake):
    def __init__(self, settings, *results, chats=(), messages=()):
        super().__init__(settings, *results)
        self.chats, self.messages, self.used = list(chats), list(messages), []
        self.continues_as = None

    def list_chats(self, session):
        return self.chats

    def open_chat(self, session, chat_id):
        if all(chat.chat_id != chat_id for chat in self.chats):
            return None
        self.opened = type("Session", (), {"scope": session.scope, "chat_id": self.continues_as or chat_id})()
        return self.opened, self.messages

    async def send(self, session, text, on_progress):
        self.used.append(session)
        return await super().send(session, text, on_progress)


def chat(number, title):
    return ChatInfo(chat_id=number, title=title, created_at=WHEN, updated_at=WHEN)


def test_list_open_and_go_on(run, settings):
    messages = [message("user", "Returns in [red]May[/red]?\x1b[2J"), message("assistant", "They **fell** by 4%.")]
    fake = Chats(settings, ok(), chats=[chat(7, "Returns\x1b[2J in May")], messages=messages)
    _, out, fake = run("/chats", "/open 7", "and in June?", fake=fake)
    for part in ("7. Returns", "(5 Mar 2026)", "> Returns in [red]May[/red]?", "They fell by 4%.", "back in chat 7"):
        assert part in out
    assert "\x1b[2J" not in out and fake.sent == ["and in June?"] and fake.used == [fake.opened]


def test_changed_brands_start_a_new_chat(run, settings):
    fake = Chats(settings, chats=[chat(7, "Returns")])
    fake.continues_as = 8
    _, out, _ = run("/open 7", fake=fake)
    assert "Your brands have changed" in out and "back in chat" not in out


def test_no_chats(run, settings):
    _, out, _ = run("/chats", fake=Chats(settings))
    assert "no earlier chats" in out


@pytest.mark.parametrize("line", ["/open", "/open x", "/open 1 2", "/open -1", "/open 9", "/open " + "9" * 30])
def test_a_wrong_number_stays_in_the_current_chat(run, settings, line):
    fake = Chats(settings, ok(), ok(), chats=[chat(7, "Returns")])
    _, out, fake = run("hi", line, "next", fake=fake)
    assert ("chat number" in out or "no chat with that number" in out) and fake.used[0] is fake.used[1]


def test_old_choices_do_not_answer_in_the_opened_chat(run, settings):
    question = TurnResult(status="ok", reply=Reply(kind="question", text="Which?", choices=["By spend", "By orders"]))
    fake = Chats(settings, question, ok(), chats=[chat(7, "Returns")])
    _, _, fake = run("best customers?", "/open 7", "1", fake=fake)
    assert fake.sent == ["best customers?", "1"]


def test_an_error_does_not_end_the_chat(run, settings):
    fake = Chats(settings, ok(), chats=[chat(7, "Returns")])
    fake.list_chats = lambda session: 1 / 0
    _, out, fake = run("/chats", "next", fake=fake)
    assert "Something went wrong" in out and fake.sent == ["next"]
