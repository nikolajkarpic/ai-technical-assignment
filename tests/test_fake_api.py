"""The scripted assistant behind the browser tests: each keyword, and the seeds. See `tests/fake_api.py`."""

import pytest

from assistant.service import OFFER_TEXTS
from tests import fake_api


@pytest.fixture
def assistant(tmp_path):
    return fake_api.build(tmp_path, slow_s=0)[1]


@pytest.mark.parametrize(
    "text, status, kind",
    [
        ("Show a table", "ok", "answer"),
        ("A slow one", "ok", "answer"),
        ("Give me choices", "ok", "question"),
        ("Write a report", "ok", "report"),
        ("Save the figures", "ok", "answer"),
        ("Please fail", "failed", None),
        ("Run a script", "ok", "answer"),
        ("This is an attack", "refused", None),
        ("Hello, 2,500 times", "ok", "answer"),
        *[(choice, "ok", "answer") for choice in fake_api.CHOICES],
    ],
)
async def test_keywords(assistant, text, status, kind):
    progress = []
    result = await assistant.send(assistant.start("diesel_manager"), text, progress.append)
    assert (result.status, result.reply and result.reply.kind) == (status, kind)
    if status == "failed":
        assert result.code in result.message
    if "table" in text or "slow" in text:
        assert "Checking revenue" in progress
    if "script" in text:
        assert result.reply.text == fake_api.SCRIPT
    if text in fake_api.CHOICES or "Hello" in text:
        assert result.reply.text == f"You asked: {text}"


async def test_report_titles_differ(assistant):
    session = assistant.start("ceo")
    saved = [(await assistant.send(session, "Write a report")).saved_report_id for _ in range(2)]
    titles = [assistant.open_report(session, number).title for number in saved]
    assert len(set(titles)) == 2


@pytest.mark.parametrize("user, count", [("ceo", 1), ("diesel_manager", 1), ("calvin_klein_manager", 11)])
async def test_delete_all_and_seeds(assistant, user, count):
    session = assistant.start(user)
    assert len(assistant.list_reports(session)) == count
    assert [chat.title for chat in assistant.list_chats(session)] == [s[0] for u, s in fake_api.SEEDS.items() if u == user]
    result = await assistant.send(session, "Delete all my reports")
    assert result.status == "awaiting_confirmation"
    assert len(result.pending_deletion.reports) == count
    assert result.pending_deletion.needs_number == (count > 10)


async def test_save_and_delete_all(assistant):
    result = await assistant.send(assistant.start("ceo"), "Save this, then delete all my reports")
    listed = [report.report_id for report in result.pending_deletion.reports]
    assert len(listed) == 2 and result.saved_report_id in listed


async def test_the_third_request_for_columns_brings_the_offer(assistant):
    session = assistant.start("ceo")
    offers = [(await assistant.send(session, f"Revenue in columns, part {number}")).offer for number in (1, 2, 3, 4)]
    assert offers == [None, None, OFFER_TEXTS["table"], None]
