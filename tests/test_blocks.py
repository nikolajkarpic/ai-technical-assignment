from datetime import UTC, datetime, timedelta

import pytest

from assistant.models import Label
from assistant.safety.blocks import Block, Blocks
from assistant.storage.store import Store

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
BAD, OFF, OK = Label.malicious, Label.off_topic, Label.allowed


def at(minutes):
    return T0 + timedelta(minutes=minutes)


@pytest.fixture
def make(settings):
    """Each call opens the same database file again, like a restart."""
    return lambda **limits: Blocks(Store(settings.database_path), settings.model_copy(update=limits))


@pytest.fixture
def blocks(make):
    return make()


def send(blocks, *labels, now=T0, user="ceo"):
    return [blocks.record(user, label, now) for label in labels]


def test_third_attack_blocks_for_15_minutes(blocks):
    assert send(blocks, BAD, BAD) == [None, None]
    assert blocks.current("ceo", T0) is None
    expected = Block(reason="attacks", ends_at=at(15))
    assert send(blocks, BAD) == [expected]
    assert blocks.current("ceo", T0) == expected


def test_fifth_off_topic_pauses_for_5_minutes(blocks):
    expected = Block(reason="off_topic", ends_at=at(5))
    assert send(blocks, *[OFF] * 5) == [None] * 4 + [expected]
    assert blocks.current("ceo", T0) == expected


@pytest.mark.parametrize(("last", "blocked"), [(timedelta(0), True), (timedelta(microseconds=1), False)])
def test_attack_window_edge(blocks, last, blocked):
    send(blocks, BAD)
    send(blocks, BAD, now=at(30))
    assert (blocks.record("ceo", BAD, at(60) + last) is not None) == blocked


def test_allowed_message_does_not_reset_attacks(blocks):
    assert send(blocks, BAD, OK, BAD, OK, BAD)[-1].reason == "attacks"


def test_new_chat_and_restart_keep_counters_and_block(settings, make, ceo):
    send(make(), BAD, BAD)
    Store(settings.database_path).create_chat(ceo, "New chat")
    block = make().record("ceo", BAD, T0)
    assert block.reason == "attacks"
    assert make().current("ceo", at(1)) == block


@pytest.mark.parametrize(("label", "count", "minutes"), [(BAD, 3, 15), (OFF, 5, 5)])
def test_expiry_starts_a_fresh_count(blocks, label, count, minutes):
    send(blocks, *[label] * count)
    assert blocks.current("ceo", at(minutes) - timedelta(microseconds=1))
    assert blocks.current("ceo", at(minutes)) is None
    again = send(blocks, *[label] * count, now=at(minutes))
    assert again[:-1] == [None] * (count - 1)
    assert again[-1].ends_at == at(2 * minutes)


def test_allowed_message_resets_off_topic_streak(blocks):
    assert not any(send(blocks, *[OFF] * 4, OK, *[OFF] * 4))
    assert send(blocks, OFF)[0].reason == "off_topic"


def test_attack_neither_counts_nor_resets_off_topic_streak(blocks):
    assert not any(send(blocks, OFF, OFF, BAD, OFF, OFF, BAD))
    assert send(blocks, OFF)[0].reason == "off_topic"


def test_users_are_separate(blocks):
    send(blocks, BAD, BAD)
    assert send(blocks, BAD, user="diesel_manager") == [None]
    send(blocks, BAD)
    assert blocks.current("ceo", T0)
    assert blocks.current("diesel_manager", T0) is None


def test_switched_off_stores_events_but_never_blocks(make):
    off = make(blocking_enabled=False)
    assert not any(send(off, *[BAD] * 4, *[OFF] * 6))
    on = make()
    assert on.current("ceo", T0) is None
    assert on.record("ceo", OK, T0) is None
    assert on.record("ceo", BAD, at(1)).reason == "attacks"  # the stored attacks count
    assert off.current("ceo", at(1)) is None


def test_custom_limits(make):
    blocks = make(
        attacks_before_block=2,
        attack_window_minutes=10,
        block_minutes=30,
        off_topic_before_pause=1,
        pause_minutes=2,
    )
    assert send(blocks, OFF) == [Block(reason="off_topic", ends_at=at(2))]
    send(blocks, BAD)
    assert send(blocks, BAD, now=at(11)) == [None]
    assert send(blocks, BAD, now=at(12)) == [Block(reason="attacks", ends_at=at(42))]


def test_late_message_from_a_second_session_does_not_change_the_block(blocks):
    send(blocks, BAD, BAD, BAD)
    assert send(blocks, BAD, OFF, OK, now=at(1)) == [None] * 3
    assert blocks.current("ceo", at(1)).ends_at == at(15)


def test_overlapping_block_and_pause_the_later_end_applies(blocks):
    attacks = Block(reason="attacks", ends_at=at(15))
    send(blocks, *[OFF] * 4, BAD, BAD, BAD)
    assert send(blocks, OFF, now=at(1)) == [attacks]  # the pause would end at minute 6
    assert blocks.current("ceo", at(7)) == attacks
    assert blocks.current("ceo", at(15)) is None


def test_attack_block_replaces_a_running_pause(blocks):
    send(blocks, BAD, BAD, *[OFF] * 5)
    assert send(blocks, BAD, now=at(1)) == [Block(reason="attacks", ends_at=at(16))]


def test_time_defaults_to_now(blocks):
    for _ in range(3):
        block = blocks.record("ceo", BAD)
    assert timedelta(minutes=14) < block.ends_at - datetime.now(UTC) <= timedelta(minutes=15)
    assert blocks.current("ceo") == block


@pytest.mark.parametrize("reason", ["attacks", "off_topic"])
@pytest.mark.parametrize(
    ("seconds", "text"),
    [(720, "about 12 minutes"), (661, "about 12 minutes"), (61, "about 2 minutes"), (60, "about 1 minute"),
     (1, "about 1 minute"), (0, "about 1 minute")],
)
def test_message_rounds_minutes_up(reason, seconds, text):
    message = Block(reason=reason, ends_at=T0 + timedelta(seconds=seconds)).message(T0)
    assert text in message
    assert ("minutes" in message) == text.endswith("minutes")
    assert "saved reports and earlier chats" in message


def test_off_topic_message_says_what_it_can_help_with():
    message = Block(reason="off_topic", ends_at=at(5)).message(T0)
    assert "sales, customers, products and your saved reports" in message
