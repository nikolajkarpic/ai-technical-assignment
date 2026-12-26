"""Style notes from the message to the next chat: saved by the tool, shown by code, told to the model."""

import logging

import pytest

from assistant.memory import KINDS
from assistant.models import Preferences, TurnRecord
from assistant.service import MEMORY_DOWN_TEXT
from assistant.tracing.report import trace_view
from tests.test_export import LANGFUSE, langfuse, posted, spans_of  # noqa: F401
from tests.test_preferences import DONE, style
from tests.test_service import (  # noqa: F401
    HELLO,
    QUERY,
    broken,
    frame,
    keys,
    make,
    no_waits,
    stored,
    traces,
)
from tests.test_tone_flow import spy
from tests.test_trace_report import render

TEXT = "In product answers: bold the numbers, category before price"
MEANING = "star products = products with the most items sold"
HEADING = "# What the user asked you to remember"
SHOWN = f'I will remember: "{TEXT}"'


def note(text=TEXT, **changes):
    return ("remember", {"kind": "style_note", "text": text} | changes)


def gone(*items, everything=False):
    return ("forget", {"items": list(items), "everything": everything})


def saved(assistant, user_id="ceo"):
    return [item.text for item in assistant._store.list_memories(user_id)]


async def test_saved_shown_and_used_after_a_restart_only_for_this_user(make):  # noqa: F811
    seen = []
    assistant = make(note(), DONE, seen=seen)
    session = assistant.start("ceo")
    result = await assistant.send(session, "Always bold the numbers")
    assert (result.status, result.reply.text, result.offer) == ("ok", "Done.", SHOWN)
    assert stored(assistant, session)[-1].text == f"Done.\n\n{SHOWN}"
    assert HEADING not in seen[0] and f"Saved as number 1: {TEXT!r}" in seen[1]
    [step] = [step for step in traces(assistant)[-1].steps if step.kind == "tool"]
    assert step.detail == {"kind_of_item": "style_note", "replaces": None, "item": 1}
    assert TEXT not in assistant._settings.trace_path.read_text("utf-8")

    seen = []
    restarted = make(HELLO, HELLO, seen=seen)
    assert (await restarted.send(restarted.start("ceo"), "Hello")).offer is None
    await restarted.send(restarted.start("diesel_manager"), "Hello")
    assert HEADING in seen[0] and f"<memory>\n1. {TEXT}\n</memory>" in seen[0] and KINDS["style_note"].use in seen[0]
    assert HEADING not in seen[1] and TEXT not in seen[1]


@pytest.mark.parametrize(
    "end",
    [{"kind": "question", "text": "Which period?"}, {"kind": "declined", "text": "I cannot."},
     {"kind": "answer", "text": "Part.", "missing": "The rest."}],
)
async def test_what_was_saved_is_shown_after_every_kind_of_reply(make, end):  # noqa: F811
    assistant = make(note(), end)
    assert (await assistant.send(assistant.start("ceo"), "Always bold")).offer == SHOWN


async def test_what_was_saved_is_shown_when_the_answer_fails(make):  # noqa: F811
    bad = {"kind": "answer", "text": "Write to jane.doe@example.com"}
    assistant = make(note(), bad, bad, bad)
    session = assistant.start("ceo")
    result = await assistant.send(session, "Always bold")
    assert (result.status, result.offer) == ("failed", SHOWN) and SHOWN in stored(assistant, session)[-1].text


async def test_a_saved_note_goes_before_an_offer_which_is_not_lost(make):  # noqa: F811
    once = style("table", lasting=False)
    assistant = make([once, note()], DONE, once, DONE)
    for number in range(2):
        assistant._store.count_style_request("ceo", f"earlier {number}", "format", "table")
    assert (await assistant.send(assistant.start("ceo"), "A table, and always bold")).offer == SHOWN
    assert "tables" in (await assistant.send(assistant.start("ceo"), "A table")).offer


async def test_a_reply_next_to_the_call_is_sent_again(make):  # noqa: F811
    seen = []
    assistant = make([note(), ("reply", {"kind": "answer", "text": "Too early."})], DONE, seen=seen)
    result = await assistant.send(assistant.start("ceo"), "Always bold")
    assert result.reply.text == "Done." and "before you saw the result of remember" in seen[1]


async def test_the_sixth_note_replaces_one_only_when_told(make):  # noqa: F811
    seen = []
    assistant = make(note("Sixth"), DONE, note("Sixth", replaces=2), DONE, seen=seen)
    for number in range(1, 6):
        assistant._store.save_memory("ceo", "style_note", f"Note {number}", 5)
    session = assistant.start("ceo")
    assert (await assistant.send(session, "Always sixth")).offer is None
    assert "Not saved" in seen[1] and "5. Note 5" in seen[1] and "Sixth" not in saved(assistant)
    assert (await assistant.send(session, "Replace the second")).offer == 'I will remember: "Sixth"'
    assert saved(assistant) == ["Note 1", "Sixth", "Note 3", "Note 4", "Note 5"]


@pytest.mark.parametrize(
    ("args", "told"),
    [
        (note("Mail jane.doe@example.com"), "private data"),
        (note("Like [NAME_1]"), "private data"),
        (note("Bold", replaces=7), "no saved item with this number"),
        (note("a" * 151), "at most 150"),
        (note(kind="later_kind"), ""),
        (note("best customers means most orders", kind="definition"), "term = meaning"),
        (note("our revenue = all items, also returned", kind="definition"), "one meaning for the whole company"),
    ],
)
async def test_a_refused_text_is_not_saved(make, caplog, args, told):  # noqa: F811
    seen = []
    assistant = make(args, DONE, seen=seen)
    result = await assistant.send(assistant.start("ceo"), "Always this")
    assert result.status == "ok" and result.offer is None and saved(assistant) == [] and told in seen[1]
    assert "jane.doe" not in caplog.text + assistant._settings.trace_path.read_text("utf-8")


async def test_forget_some_or_everything(make):  # noqa: F811
    seen = []
    assistant = make(gone(1, 9), DONE, gone(), gone(everything=True), DONE, HELLO, seen=seen)
    for text in ("One", "Two"):
        assistant._store.save_memory("ceo", "style_note", text, 5)
    assistant._store.save_memory("diesel_manager", "style_note", "Theirs", 5)
    assistant._store.set_preference("ceo", "format", "table")
    session = assistant.start("ceo")
    await assistant.send(session, "Forget the first")
    assert "Forgotten: 1. Not found: 9." in seen[1] and saved(assistant) == ["Two"]
    assert (await assistant.send(session, "Forget everything")).status == "ok"
    assert saved(assistant) == [] and assistant._store.get_preferences("ceo") == Preferences()
    assert saved(assistant, "diesel_manager") == ["Theirs"]
    await assistant.send(session, "Hello")
    assert HEADING not in seen[-1]


async def test_saved_and_forgotten_in_one_message_is_not_announced(make):  # noqa: F811
    assistant = make(note(), gone(1), DONE)
    assert (await assistant.send(assistant.start("ceo"), "Bold. No, forget it")).offer is None


@pytest.mark.parametrize("method", ["save_memory", "forget_memories", "list_memories"])
async def test_a_broken_memory_never_costs_the_answer(make, monkeypatch, method):  # noqa: F811
    seen = []
    first = {"save_memory": [note()], "forget_memories": [gone(1)], "list_memories": []}[method]
    assistant = make(*first, DONE, seen=seen)
    monkeypatch.setattr(assistant._store, method, broken)
    told = MEMORY_DOWN_TEXT if method == "list_memories" else None
    result = await assistant.send(assistant.start("ceo"), "Always bold")
    assert (result.status, result.reply.text, result.offer) == ("ok", "Done.", told)
    if method == "list_memories":
        assert "It could not be read" in seen[0] and traces(assistant)[-1].memory == ["not readable"]
    else:
        assert "Tell the user" in seen[1]


async def test_items_that_fail_the_check_are_left_out_but_can_be_forgotten(make, caplog):  # noqa: F811
    seen = []
    assistant = make(gone(1, 2), DONE, seen=seen)
    store = assistant._store
    store.save_memory("ceo", "style_note", "Mail jane.doe@example.com", 5)
    store.save_memory("ceo", "later_kind", "Secretive", 5)
    store.save_memory("ceo", "style_note", TEXT, 5)
    await assistant.send(assistant.start("ceo"), "Forget the hidden ones")
    assert "can be forgotten: 1, 2." in seen[0] and f"3. {TEXT}" in seen[0]
    assert "jane.doe" not in seen[0] + caplog.text and "Secretive" not in seen[0] + caplog.text
    assert saved(assistant) == [TEXT] and traces(assistant)[-1].memory == [
        "style_note 3", "style_note 1 left out", "later_kind 2 left out"
    ]


async def test_the_part_for_all_users_is_the_same_and_the_turn_does_not_change(make):  # noqa: F811
    assistant = make()
    session = assistant.start("ceo")
    sent = spy(assistant, ("reply", HELLO), note(), ("reply", DONE), ("reply", HELLO))
    for text in ("Hello", "Always bold", "Hello"):
        await assistant.send(session, text)
    static = [
        [part.content for part in info.model_request_parameters.instruction_parts if not part.dynamic] for info in sent
    ]
    assert static[0] and all(parts == static[0] for parts in static)
    assert sent[1].instructions == sent[2].instructions and TEXT in sent[3].instructions


async def test_a_note_with_an_amount_can_be_listed_but_is_no_source_of_figures(make):  # noqa: F811
    amount = "Bold amounts over $1,000"
    listed, invented = ({"kind": "answer", "text": text} for text in (f"I remember: {amount}", "Revenue was $1,000."))
    assistant = make(listed, invented, invented, invented)
    assistant._store.save_memory("ceo", "style_note", amount, 5)
    assert (await assistant.send(assistant.start("ceo"), "What do you remember?")).reply.text == listed["text"]
    assert (await assistant.send(assistant.start("ceo"), "Revenue?")).status == "failed"


@pytest.mark.parametrize(
    ("notes", "listed"),
    [
        (["Flag return rates < 10%"], "1. Flag return rates < 10%"),
        (["Bold <b>amounts over $1,000"], "Bold (b>amounts over $1,000"),
        (["Bold amounts", "Bold amounts over $1,000"], "Bold amounts, and bold amounts over $1,000."),
        (["Compare with the sales in 2015"], "Compare with the sales in 2015"),
    ],
)
async def test_every_note_can_be_listed(make, notes, listed):  # noqa: F811
    assistant = make({"kind": "answer", "text": listed})
    for text in notes:
        assistant._store.save_memory("ceo", "style_note", text, 5)
    result = await assistant.send(assistant.start("ceo"), "What do you remember?")
    assert (result.status, result.reply.text) == ("ok", listed)


async def test_a_quoted_note_is_not_questioned_next_to_figures(make, fake_runner):  # noqa: F811
    fake_runner.results = [frame()]
    amount = "Bold amounts over $987,000"
    assistant = make(QUERY, {"kind": "answer", "text": f"Revenue was **$1,234**. I follow your note: {amount}"})
    assistant._store.save_memory("ceo", "style_note", amount, 5)
    result = await assistant.send(assistant.start("ceo"), "Revenue?")
    assert result.status == "ok" and amount in result.reply.text
    assert not [step for step in traces(assistant)[-1].steps if step.kind == "check"]


async def test_traces_and_the_export_name_the_items_without_their_text(make, posted):  # noqa: F811
    assistant = make(HELLO, **LANGFUSE)
    assistant._store.save_memory("ceo", "style_note", TEXT, 5)
    await assistant.send(assistant.start("ceo"), "Hi")
    assistant.close()
    (turn,), [request] = traces(assistant), posted
    assert turn.memory == ["style_note 1"] and "memory: style_note 1" in render(trace_view(turn))
    assert spans_of(request)["turn"][1]["observation.metadata.memory"] == "style_note 1"
    assert TEXT.encode() not in request.body and TEXT not in assistant._settings.trace_path.read_text("utf-8")
    old = turn.model_dump(mode="json")
    del old["memory"]
    assert TurnRecord.model_validate(old).memory == [] and "memory:" not in render(trace_view(TurnRecord.model_validate(old)))


async def test_a_waiting_deletion_also_shows_it(make, caplog):  # noqa: F811
    caplog.set_level(logging.ERROR)
    assistant = make(note(), ("delete_reports", {"text": "Client X"}))
    session = assistant.start("ceo")
    assistant._store.save_report("ceo", session.chat_id, "Client X", "Text")
    result = await assistant.send(session, "Always bold, and delete Client X")
    assert result.status == "awaiting_confirmation" and result.offer == SHOWN and not caplog.records


# Personal definitions


async def test_a_definition_is_saved_shown_and_told_to_the_model_only_for_this_user(make):  # noqa: F811
    seen = []
    assistant = make(note(MEANING, kind="definition"), DONE, HELLO, HELLO, seen=seen)
    assistant._store.save_memory("ceo", "style_note", TEXT, 5)
    result = await assistant.send(assistant.start("ceo"), "Remember what star products are")
    assert result.offer == f'I will remember: "{MEANING}"'
    await assistant.send(assistant.start("ceo"), "Star products?")
    await assistant.send(assistant.start("diesel_manager"), "Star products?")
    assert all(f"<memory>\n{item}\n</memory>" in seen[2] for item in (f"1. {TEXT}", f"2. {MEANING}"))
    assert KINDS["definition"].use in seen[2] and MEANING not in seen[3]
    assert traces(assistant)[-2].memory == ["style_note 1", "definition 2"]
    assert MEANING not in assistant._settings.trace_path.read_text("utf-8")


async def test_a_new_meaning_replaces_the_one_of_the_same_term(make):  # noqa: F811
    assistant = make(note("Star product = most orders", kind="definition"), DONE)
    for text in (MEANING, "core range = jeans"):
        assistant._store.save_memory("ceo", "definition", text, 10)
    await assistant.send(assistant.start("ceo"), "Remember: a star product has the most orders")
    assert saved(assistant) == ["Star product = most orders", "core range = jeans"]


async def test_the_limits_of_the_kinds_are_apart(make):  # noqa: F811
    seen = []
    assistant = make(note("term k = jeans", kind="definition"), DONE, note(), DONE, seen=seen)
    for letter in "abcdefghij":
        assistant._store.save_memory("ceo", "definition", f"term {letter} = jeans", 10)
    session = assistant.start("ceo")
    assert (await assistant.send(session, "Remember term k")).offer is None and "already has 10" in seen[1]
    assert (await assistant.send(session, "Always bold")).offer == SHOWN


@pytest.mark.parametrize("how", ["none", "note", "saved before", "saved now", "left out", "not readable"])
async def test_no_shared_example_from_an_answer_with_a_personal_definition(make, fake_runner, monkeypatch, how):  # noqa: F811
    fake_runner.results = [frame()]
    first = [note(MEANING, kind="definition")] if how == "saved now" else []
    assistant = make(*first, QUERY, {"kind": "answer", "text": "Revenue was $1,234."})
    store = assistant._store
    if how == "note":
        store.save_memory("ceo", "style_note", TEXT, 5)
    if how in ("saved before", "left out"):
        store.save_memory("ceo", "definition", MEANING if how == "saved before" else "revenue = all", 10)
    if how == "not readable":
        monkeypatch.setattr(store, "list_memories", broken)
    session = assistant.start("ceo")
    answer = await assistant.send(session, "Who are the best customers?")
    assert answer.status == "ok" and await assistant.rate(session, answer.answer_id, "good")
    assert len(store.list_suggestions()) == (how in ("none", "note"))
    with store._connect() as conn:
        assert [row[0] for row in conn.execute("SELECT rating FROM ratings")] == ["good"]


async def test_the_limit_in_a_definition_may_be_said_in_other_words(make):  # noqa: F811
    reply = {"kind": "answer", "text": "To you, a VIP spent more than $500 and joined before 2015."}
    assistant = make(reply, reply, reply, reply)
    assistant._store.save_memory("ceo", "definition", "VIP = over $500 spent, joined before 2015", 10)
    assert (await assistant.send(assistant.start("ceo"), "What is a VIP to me?")).status == "ok"
    assert (await assistant.send(assistant.start("diesel_manager"), "What is a VIP to me?")).status == "failed"


async def test_saving_does_not_hide_that_the_memory_could_not_be_read(make, monkeypatch):  # noqa: F811
    assistant = make(note(), DONE)
    listed, calls = assistant._store.list_memories, []

    def fails_once(user_id):
        calls.append(user_id)
        return broken() if len(calls) == 1 else listed(user_id)

    monkeypatch.setattr(assistant._store, "list_memories", fails_once)
    result = await assistant.send(assistant.start("ceo"), "Always bold")
    assert result.offer == f"{MEMORY_DOWN_TEXT}\n{SHOWN}"
