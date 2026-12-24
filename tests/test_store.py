import sqlite3
import threading
from datetime import UTC, datetime, timedelta, timezone
from typing import get_args

import pytest

from assistant.models import AnswerFormat, Depth, Label, Scope
from assistant.storage.store import Store

DIESEL, CK, CEO = "diesel_manager", "calvin_klein_manager", "ceo"
NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "new" / "folder" / "store.db"


@pytest.fixture
def store(path):
    return Store(path)


@pytest.fixture
def chat(store, diesel):
    return store.create_chat(diesel).chat_id


@pytest.fixture
def ck_chat(store, ck):
    return store.create_chat(ck).chat_id


@pytest.fixture
def save(store, chat):
    """Save a report of the Diesel manager and return its number."""
    return lambda title, text="text", **more: store.save_report(DIESEL, chat, title, text, **more).report_id


def ids(reports):
    return [report.report_id for report in reports]


def rows(path, sql):
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


# Chats


def test_chat_and_messages(store, diesel, chat):
    created = store.get_chat(DIESEL, chat)
    assert created.title == "New chat"
    assert created.created_at.utcoffset() == timedelta(0)

    store.set_chat_title(DIESEL, chat, "Sales")
    store.add_message(DIESEL, chat, "t1", "user", "hello")
    store.add_message(DIESEL, chat, "t1", "assistant", "sorry", status="failed")

    messages = store.list_messages(DIESEL, chat)
    assert [(m.role, m.text, m.status) for m in messages] == [("user", "hello", "ok"), ("assistant", "sorry", "failed")]
    assert messages[0].created_at.utcoffset() == timedelta(0)
    changed = store.get_chat(DIESEL, chat)
    assert changed.title == "Sales"
    assert changed.updated_at > created.updated_at
    with pytest.raises(sqlite3.IntegrityError):
        store.add_message(DIESEL, chat, "t2", "system", "x")


def test_list_chats_newest_activity_first_without_empty_ones(store, diesel):
    first, second, _empty = (store.create_chat(diesel).chat_id for _ in range(3))
    for chat_id in (first, second, first):
        store.add_message(DIESEL, chat_id, "t", "user", "x")
    assert [c.chat_id for c in store.list_chats(DIESEL)] == [first, second]
    assert [c.chat_id for c in store.list_chats(DIESEL, limit=1)] == [first]


def test_model_history_last_ones_oldest_first(store, chat):
    for history in ("a", None, "b", "c", None):
        store.add_message(DIESEL, chat, "t", "assistant", "x", model_history=history)
    assert store.model_history(DIESEL, chat, 2) == ["b", "c"]
    assert store.model_history(DIESEL, chat, 10) == ["a", "b", "c"]


def test_same_brands(store, ceo, ck, diesel):
    chat = store.create_chat(ck).chat_id
    assert store.same_brands(ck, chat)
    assert store.same_brands(ck.model_copy(update={"brands": ck.brands[::-1]}), chat)
    assert not store.same_brands(ck.model_copy(update={"brands": ck.brands[:1]}), chat)
    assert not store.same_brands(Scope(user_id=CK, name="x", all_brands=True), chat)
    assert not store.same_brands(Scope(user_id=CK, name="x"), chat)
    assert not store.same_brands(ck.model_copy(update={"user_id": DIESEL}), chat)
    assert not store.same_brands(ck, 999)
    ceo_chat = store.create_chat(ceo).chat_id
    assert store.same_brands(ceo, ceo_chat)
    assert not store.same_brands(Scope(user_id=CEO, name="x"), ceo_chat)


@pytest.mark.parametrize("user", [CK, CEO, "", "Diesel_Manager", "%"])
def test_chats_of_others_look_missing(store, chat, user):
    store.add_message(DIESEL, chat, "t", "assistant", "private", model_history="private")
    for chat_id in (chat, 999, 2**70):
        assert store.get_chat(user, chat_id) is None
    assert store.list_chats(user) == []
    errors = set()
    for chat_id in (chat, 999):
        assert store.list_messages(user, chat_id) == []
        assert store.model_history(user, chat_id, 5) == []
        for call in (
            lambda: store.add_message(user, chat_id, "t", "user", "x"),
            lambda: store.set_chat_title(user, chat_id, "x"),
            lambda: store.save_report(user, chat_id, "x", "x"),
            lambda: store.create_deletion(user, chat_id, [1]),
        ):
            with pytest.raises(LookupError) as error:
                call()
            errors.add(str(error.value))
    assert errors == {"no such chat"}
    assert store.get_chat(DIESEL, chat).title == "New chat"
    assert len(store.list_messages(DIESEL, chat)) == 1


# Reports


def test_save_list_and_read(store, chat, save):
    first = save("First", "one")
    second = save("Second", "two", version_of=first, incomplete=True)
    assert ids(store.list_reports(DIESEL)) == [second, first]
    assert ids(store.list_reports(DIESEL, limit=1)) == [second]
    report = store.get_report(DIESEL, second)
    assert (report.title, report.text, report.chat_id) == ("Second", "two", chat)
    assert (report.version_of, report.incomplete) == (first, True)
    assert store.get_report(DIESEL, first).incomplete is False
    assert report.created_at.utcoffset() == timedelta(0)


@pytest.mark.parametrize("user", [CK, CEO])
def test_reports_of_others_look_missing(store, chat, save, user, ceo, ck):
    report = save("Client X", "Client X")
    own_chat = store.create_chat({CK: ck, CEO: ceo}[user]).chat_id
    for report_id in (report, 999, 2**70):
        assert store.get_report(user, report_id) is None
        assert store.find_reports(user, report_ids=[report_id]) == []
        assert store.create_deletion(user, own_chat, [report_id]) is None
        with pytest.raises(LookupError, match="^no such report$"):
            store.save_report(user, own_chat, "x", "x", version_of=report_id)
    assert store.list_reports(user) == []
    assert store.find_reports(user, text="Client X") == []
    assert store.find_reports(user, chat_id=chat) == []
    assert store.get_report(DIESEL, report)


def test_find_by_chat_and_ids(store, diesel, chat, save):
    first, second = save("a"), save("b")
    other = store.save_report(DIESEL, store.create_chat(diesel).chat_id, "c", "c").report_id
    assert ids(store.find_reports(DIESEL, chat_id=chat)) == [second, first]
    assert ids(store.find_reports(DIESEL, report_ids=[first, other, 999])) == [other, first]
    assert store.find_reports(DIESEL, report_ids=[]) == []


def test_find_needs_exactly_one_criterion(store):
    for criteria in ({}, {"text": "a", "chat_id": 1}, {"text": "", "report_ids": []}):
        with pytest.raises(ValueError):
            store.find_reports(DIESEL, **criteria)


@pytest.mark.parametrize(
    ("search", "text", "found"),
    [
        ("Client X", "about client x.", True),
        ("Client X", "(Client X's sales)", True),
        ("Client X", "Client\n  X", True),
        ("Client X", "Client XY", False),
        ("Client X", "MyClient X", False),
        ("Client X", "Client X2", False),
        ("Client X", "Client XY and Client X", True),
        ("Client X", "X Client", False),
        ("client", "client_x", True),
        ("  Client X ", "Client X", True),
        ("ÉTÉ", "Vente d'été", True),
        ("e\u0301te\u0301", "ÉTÉ", True),
        ("été", "étés", False),
        ("ДЖИНСЫ", "новые джинсы", True),
        ("STRASSE", "Straße", True),
        ("100%", "up 100% now", True),
        ("100%", "1000", False),
        ("%", "no percent sign", False),
        ("%", "5% more", True),
        ("_", "abc", False),
        ("a_b", "axb", False),
        ("a_b", "a_b", True),
        (".*", "anything", False),
        ("[a-z]", "b", False),
        ("C++ (new)", "the C++ (new) line", True),
        ("' OR 1=1 --", "anything", False),
        ("back\\slash", "back\\slash", True),
        ("", "anything", False),
        (" \n\t", "anything at all", False),
    ],
)
def test_text_search(store, save, search, text, found):
    in_text = save("zzz", text)
    in_title = save(text, "zzz")
    assert ids(store.find_reports(DIESEL, text=search)) == ([in_title, in_text] if found else [])


# Deletion


def test_delete_exactly_the_list_shown(store, chat, save, path):
    first, second, kept = save("Client X 1"), save("Client X 2"), save("Other")
    pending = store.create_deletion(DIESEL, chat, [first, second, first, 999])
    assert ids(pending.reports) == [second, first]
    assert store.get_pending(DIESEL, pending.request_id) == pending
    later = save("Client X 3")

    assert ids(store.confirm_deletion(DIESEL, pending.request_id)) == [second, first]
    assert ids(store.list_reports(DIESEL)) == [later, kept]
    assert store.get_report(DIESEL, first) is None
    assert store.get_pending(DIESEL, pending.request_id) is None

    assert store.confirm_deletion(DIESEL, pending.request_id) == []
    assert ids(store.list_reports(DIESEL)) == [later, kept]
    assert not store.cancel_pending(DIESEL, pending.request_id)
    [(user, report_ids, status, answered)] = rows(
        path, "SELECT user_id, report_ids, status, answered_at FROM deletion_requests"
    )
    assert (user, report_ids, status) == (DIESEL, f"[{second}, {first}]", "deleted")
    assert answered


def test_ids_of_others_are_dropped(store, chat, ck_chat, save):
    mine = save("mine")
    theirs = store.save_report(CK, ck_chat, "theirs", "x").report_id
    pending = store.create_deletion(DIESEL, chat, [mine, theirs])
    assert ids(pending.reports) == [mine]
    assert ids(store.confirm_deletion(DIESEL, pending.request_id)) == [mine]
    assert store.get_report(CK, theirs)


@pytest.mark.parametrize("user", [CK, CEO])
def test_others_cannot_see_confirm_or_cancel(store, chat, save, user):
    report = save("a")
    request = store.create_deletion(DIESEL, chat, [report]).request_id
    for request_id in (request, 999):
        assert store.get_pending(user, request_id) is None
        assert store.confirm_deletion(user, request_id) == []
        assert store.cancel_pending(user, request_id) is False
    assert store.cancel_pending(user) is False
    assert store.get_report(DIESEL, report)
    assert store.get_pending(DIESEL, request)


def test_nothing_deleted_after_cancel(store, chat, save, path):
    report = save("a")
    for cancel_one in (True, False):
        request = store.create_deletion(DIESEL, chat, [report]).request_id
        assert store.cancel_pending(DIESEL, request if cancel_one else None) is True
        assert store.cancel_pending(DIESEL) is False
        assert store.get_pending(DIESEL, request) is None
        assert store.confirm_deletion(DIESEL, request) == []
    assert store.get_report(DIESEL, report)
    assert rows(path, "SELECT status FROM deletion_requests") == [("cancelled",), ("cancelled",)]


def test_new_request_cancels_only_the_users_earlier_one(store, chat, ck_chat, save):
    first, second = save("a"), save("b")
    theirs = store.save_report(CK, ck_chat, "c", "c").report_id
    ck_request = store.create_deletion(CK, ck_chat, [theirs]).request_id
    old = store.create_deletion(DIESEL, chat, [first, second]).request_id
    new = store.create_deletion(DIESEL, chat, [first]).request_id
    assert store.confirm_deletion(DIESEL, old) == []
    assert store.get_pending(DIESEL, new)
    assert store.create_deletion(DIESEL, chat, [999]) is None
    assert store.get_pending(DIESEL, new) is None
    assert store.get_pending(CK, ck_request)


def test_deleting_an_earlier_version_keeps_the_later_one(store, chat, save):
    first = save("v1")
    second = save("v2", version_of=first)
    before = store.get_report(DIESEL, second)
    store.confirm_deletion(DIESEL, store.create_deletion(DIESEL, chat, [first]).request_id)
    assert store.get_report(DIESEL, second) == before


def test_number_of_a_deleted_report_is_not_used_again(store, chat, save):
    report = save("a")
    store.confirm_deletion(DIESEL, store.create_deletion(DIESEL, chat, [report]).request_id)
    assert save("b") > report


def test_failed_confirmation_changes_nothing(store, chat, save, path):
    report = save("a")
    request = store.create_deletion(DIESEL, chat, [report]).request_id
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TRIGGER fail BEFORE UPDATE ON deletion_requests BEGIN SELECT RAISE(ABORT, 'disk error'); END"
    )
    conn.close()
    with pytest.raises(sqlite3.IntegrityError, match="disk error"):
        store.confirm_deletion(DIESEL, request)
    assert store.get_report(DIESEL, report)
    assert store.get_pending(DIESEL, request)


def test_two_confirmations_at_once_delete_once(store, chat, save):
    for _ in range(10):
        reports = [save("a"), save("b")]
        request = store.create_deletion(DIESEL, chat, reports).request_id
        barrier = threading.Barrier(2)
        results = []

        def confirm():
            barrier.wait()
            results.append(ids(store.confirm_deletion(DIESEL, request)))

        threads = [threading.Thread(target=confirm) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(results) == [[], reports[::-1]]


def test_everything_survives_reopening(store, path, chat, save):
    store.add_message(DIESEL, chat, "t", "user", "hello", model_history="[]")
    report = save("a")
    request = store.create_deletion(DIESEL, chat, [report]).request_id
    store.add_safety_event(DIESEL, Label.malicious, NOW)
    store.add_safety_event(DIESEL, Label.off_topic, NOW)
    store.add_block(CK, "attacks", NOW)

    again = Store(path)
    assert [c.chat_id for c in again.list_chats(DIESEL)] == [chat]
    assert again.model_history(DIESEL, chat, 5) == ["[]"]
    assert again.count_attacks(DIESEL, NOW) == 1
    assert again.off_topic_streak(DIESEL) == 1
    assert again.active_block(CK, NOW - timedelta(minutes=1))
    assert ids(again.confirm_deletion(DIESEL, request)) == [report]


# Safety counters


def test_count_attacks_in_window(store):
    for minutes in (-61, -60, -1):
        store.add_safety_event(DIESEL, Label.malicious, NOW + timedelta(minutes=minutes))
    store.add_safety_event(DIESEL, Label.off_topic, NOW)
    store.add_safety_event(CK, Label.malicious, NOW)
    since = NOW - timedelta(hours=1)
    assert store.count_attacks(DIESEL, since) == 2
    assert store.count_attacks(DIESEL, since.astimezone(timezone(timedelta(hours=5)))) == 2
    assert store.count_attacks(DIESEL, since + timedelta(microseconds=1)) == 1


def test_event_time_defaults_to_now(store):
    before = datetime.now(UTC)
    store.add_safety_event(DIESEL, Label.malicious)
    assert store.count_attacks(DIESEL, before) == 1
    assert store.count_attacks(DIESEL, datetime.now(UTC) + timedelta(minutes=1)) == 0


def test_off_topic_streak(store):
    def add(*labels, user=DIESEL):
        for label in labels:
            store.add_safety_event(user, label, NOW)

    assert store.off_topic_streak(DIESEL) == 0
    add(Label.off_topic, Label.malicious, Label.off_topic)
    add(Label.allowed, user=CK)
    assert store.off_topic_streak(DIESEL) == 2
    assert store.off_topic_streak(CK) == 0
    add(Label.allowed)
    assert store.off_topic_streak(DIESEL) == 0
    add(Label.off_topic)
    assert store.off_topic_streak(DIESEL) == 1


def test_block_ends(store):
    assert store.active_block(DIESEL, NOW) is None
    end = NOW + timedelta(minutes=15)
    store.add_block(DIESEL, "attacks", end)
    store.add_block(DIESEL, "off_topic", NOW + timedelta(minutes=5))
    assert store.active_block(DIESEL, NOW) == ("attacks", end)
    assert store.active_block(DIESEL, end - timedelta(microseconds=1)) == ("attacks", end)
    assert store.active_block(DIESEL, end) is None
    assert store.active_block(CK, NOW) is None


def test_block_restarts_only_its_own_counter(store):
    since = NOW - timedelta(hours=1)

    def counters(user=DIESEL):
        return store.count_attacks(user, since), store.off_topic_streak(user)

    for user in (DIESEL, CK):
        for label in (Label.malicious, Label.off_topic) * 2:
            store.add_safety_event(user, label, NOW)
    store.add_block(DIESEL, "attacks", NOW + timedelta(minutes=15))
    assert counters() == (0, 2)
    store.add_block(DIESEL, "off_topic", NOW + timedelta(minutes=5))
    assert counters() == (0, 0)
    assert counters(CK) == (2, 2)
    store.add_safety_event(DIESEL, Label.malicious, NOW)
    store.add_safety_event(DIESEL, Label.off_topic, NOW)
    assert counters() == (1, 1)


def test_wrong_reason_and_time_without_zone_are_refused(store):
    with pytest.raises(sqlite3.IntegrityError):
        store.add_block(DIESEL, "attack", NOW)
    naive = NOW.replace(tzinfo=None)
    for call in (
        lambda: store.add_block(DIESEL, "attacks", naive),
        lambda: store.add_safety_event(DIESEL, Label.malicious, naive),
        lambda: store.count_attacks(DIESEL, naive),
        lambda: store.active_block(DIESEL, naive),
    ):
        with pytest.raises(ValueError, match="time zone"):
            call()


# Tables for preferences, ratings and suggestions


@pytest.fixture
def conn(store, path):
    conn = sqlite3.connect(path, isolation_level=None)
    yield conn
    conn.close()


def insert(conn, table, **values):
    marks = ", ".join("?" * len(values))
    sql = f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})"
    return conn.execute(sql, tuple(values.values())).lastrowid


def suggest(conn, kind="example", key="sales", status="open"):
    return insert(conn, "suggestions", kind=kind, question="Sales?", question_key=key, status=status, created_at="t")


@pytest.mark.parametrize(
    "table, more",
    [
        ("preferences", {"updated_at": "t"}),
        ("style_requests", {"turn_id": "t1", "created_at": "t"}),
        ("offers", {"created_at": "t"}),
    ],
)
def test_style_tables_take_only_values_that_fit_their_kind(conn, table, more):
    for kind, value in [("format", "short"), ("depth", "table"), ("format", "show emails"), ("tone", "table")]:
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            insert(conn, table, user_id=DIESEL, kind=kind, value=value, **more)
    for kind, values in [("format", get_args(AnswerFormat)), ("depth", get_args(Depth))]:
        for value in values:
            insert(conn, table, user_id=DIESEL, kind=kind, value=value, **more)
            with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):  # one for each key
                insert(conn, table, user_id=DIESEL, kind=kind, value=value, **more)
            conn.execute(f"DELETE FROM {table}")


def test_ratings_and_suggestions_take_only_the_fixed_values(conn, chat):
    insert(conn, "ratings", turn_id="t1", user_id=DIESEL, rating="good", created_at="t")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):  # one for each answer
        insert(conn, "ratings", turn_id="t1", user_id=DIESEL, rating="bad", created_at="t")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        insert(conn, "ratings", turn_id="t2", user_id=DIESEL, rating="great", created_at="t")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        suggest(conn, kind="report")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        suggest(conn, status="done")
    message = dict(chat_id=chat, turn_id="t1", role="assistant", text="x", status="ok", created_at="t")
    insert(conn, "messages", **message, can_rate=1)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        insert(conn, "messages", **message, can_rate=2)


def test_one_open_suggestion_for_each_kind_and_question(conn):
    first = suggest(conn)
    suggest(conn, kind="test")
    suggest(conn, key="returns")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        suggest(conn)
    for status in ("approved", "rejected", "withdrawn"):  # a closed one does not block a new one
        conn.execute("UPDATE suggestions SET status = ? WHERE id = ?", (status, first))
        first = suggest(conn)


def test_a_suggestion_number_is_never_reused(conn):
    number = suggest(conn)
    conn.execute("DELETE FROM suggestions")
    assert suggest(conn) > number


def test_an_older_database_keeps_its_messages_which_cannot_be_rated(store, path, chat):
    store.add_message(DIESEL, chat, "t1", "assistant", "Sales were up.")
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE messages RENAME TO new")
    conn.execute(
        """CREATE TABLE messages (
               id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL REFERENCES chats (id),
               turn_id TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, model_history TEXT,
               status TEXT NOT NULL, created_at TEXT NOT NULL)"""
    )
    conn.execute(
        """INSERT INTO messages SELECT id, chat_id, turn_id, role, text, model_history, status, created_at
           FROM new"""
    )
    for table in ("new", "ratings", "suggestions", "offers", "style_requests", "preferences"):
        conn.execute(f"DROP TABLE {table}")
    conn.commit()
    conn.close()

    for _ in range(2):  # opening it again changes nothing
        reopened = Store(path)
        assert [message.text for message in reopened.list_messages(DIESEL, chat)] == ["Sales were up."]
        assert rows(path, "SELECT turn_id, can_rate FROM messages") == [("t1", 0)]
        assert rows(path, "SELECT COUNT(*) FROM ratings") == [(0,)]
    reopened.add_message(DIESEL, chat, "t2", "user", "And returns?")
    assert rows(path, "SELECT can_rate FROM messages WHERE turn_id = 't2'") == [(0,)]


# Tones


def test_personal_tone_is_saved_replaced_and_removed(store):
    assert store.get_tones(DIESEL) == (None, None)
    store.set_personal_tone(DIESEL, "Be brief.")
    store.set_personal_tone(DIESEL, "Be warm.")
    personal, company = store.get_tones(DIESEL)
    assert (personal.text, personal.version, company) == ("Be warm.", None, None)
    assert personal.updated_at.utcoffset() == timedelta(0)
    store.set_personal_tone(DIESEL, None)
    assert store.get_tones(DIESEL) == (None, None)


@pytest.mark.parametrize("user", [CK, CEO, "", "%"])
def test_personal_tones_of_others_are_never_seen_or_changed(store, user):
    store.set_personal_tone(DIESEL, "mine")
    assert store.get_tones(user) == (None, None)
    store.set_personal_tone(user, "theirs")
    assert store.get_tones(DIESEL)[0].text == "mine"
    store.set_personal_tone(user, None)
    assert store.get_tones(DIESEL)[0].text == "mine"


def test_company_tone_versions_restore_and_built_in(store):
    assert store.list_company_tones() == []
    first = store.add_company_tone(CEO, "one")
    second = store.add_company_tone(CEO, "two")
    assert second > first
    assert store.get_tones(DIESEL)[1].version == second
    before = store.list_company_tones()

    built_in = store.add_company_tone(CEO, None)
    assert store.get_tones(DIESEL) == (None, None)

    restored = store.restore_company_tone(CEO, first)
    company = store.get_tones(DIESEL)[1]
    assert (company.version, company.text) == (restored, "one")
    versions = store.list_company_tones()
    assert [(v.version, v.text, v.restored_from, v.live) for v in versions] == [
        (restored, "one", first, True),
        (built_in, None, None, False),
        (second, "two", None, False),
        (first, "one", None, False),
    ]
    assert versions[2:] == [v.model_copy(update={"live": False}) for v in before]

    again = store.restore_company_tone(CEO, built_in)
    assert store.get_tones(DIESEL)[1] is None
    assert store.list_company_tones()[0].version == again


@pytest.mark.parametrize("version", [0, 999, -1, 2**70])
def test_restoring_an_unknown_version_adds_nothing(store, version):
    store.add_company_tone(CEO, "one")
    assert store.restore_company_tone(CEO, version) is None
    assert len(store.list_company_tones()) == 1


def test_two_company_changes_at_once_get_two_versions(store):
    for _ in range(10):
        barrier = threading.Barrier(2)
        results = {}

        def change(text):
            barrier.wait()
            results[store.add_company_tone(CEO, text)] = text

        threads = [threading.Thread(target=change, args=(text,)) for text in ("a", "b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(results) == 2
        company = store.get_tones(CEO)[1]
        assert (company.version, company.text) == (max(results), results[max(results)])


def test_the_tables_take_1_to_500_characters(store):
    longest = "é" * 500
    store.set_personal_tone(DIESEL, longest)
    store.add_company_tone(CEO, longest)
    for text in ("", "x" * 501):
        for call in (store.set_personal_tone, store.add_company_tone):
            with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
                call(DIESEL, text)
    assert [tone.text for tone in store.get_tones(DIESEL)] == [longest, longest]
    assert len(store.list_company_tones()) == 1


def test_a_database_from_before_the_tones_keeps_its_data(store, path, chat):
    store.add_message(DIESEL, chat, "t1", "assistant", "Sales were up.")
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE company_tones")
    conn.execute("DROP TABLE personal_tones")
    conn.commit()
    conn.close()

    reopened = Store(path)
    assert [message.text for message in reopened.list_messages(DIESEL, chat)] == ["Sales were up."]
    assert reopened.get_tones(DIESEL) == (None, None)
    assert reopened.add_company_tone(CEO, "one") == 1
