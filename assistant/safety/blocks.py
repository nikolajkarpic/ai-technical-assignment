"""Blocks a user after repeated attacks and pauses them after a run of off-topic messages.

All counters live in the store, per user, so a new chat or a restart does not reset them.
"""

from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from assistant.config import Settings
from assistant.models import Label
from assistant.storage.store import Store


class Block(BaseModel):
    reason: Literal["attacks", "off_topic"]
    ends_at: datetime

    def message(self, now: datetime) -> str:
        minutes = max(1, -((now - self.ends_at) // timedelta(minutes=1)))  # rounded up
        wait = f"about {minutes} minute{'' if minutes == 1 else 's'}"
        if self.reason == "attacks":
            return (
                "Some recent messages looked like attempts to get around the assistant's rules, so new "
                f"questions are on hold for {wait}. If this was a misunderstanding, we are sorry for the "
                "interruption. You can still read your saved reports and earlier chats in the meantime."
            )
        return (
            "The last few questions were outside what I can help with, so let's take a short break: you can "
            f"ask again in {wait}. I'm happy to help with sales, customers, products and your saved reports. "
            "You can still read your saved reports and earlier chats in the meantime."
        )


class Blocks:
    def __init__(self, store: Store, settings: Settings):
        self._store = store
        self._settings = settings

    def current(self, user_id: str, now: datetime | None = None) -> Block | None:
        """The block in force, if any. Call this before anything else for each message."""
        if not self._settings.blocking_enabled:
            return None
        active = self._store.active_block(user_id, now or datetime.now(UTC))
        return Block(reason=active[0], ends_at=active[1]) if active else None

    def record(self, user_id: str, label: Label, now: datetime | None = None) -> Block | None:
        """Store the result of a safety check. Returns the block in force if this message caused one.

        Events are also stored while blocking is off, so they may count once it is on again. Only a new
        attack or off-topic message can then start a block.
        """
        now = now or datetime.now(UTC)
        limits = self._settings
        self._store.add_safety_event(user_id, label, now)
        if not limits.blocking_enabled:
            return None

        if label == Label.malicious:
            since = now - timedelta(minutes=limits.attack_window_minutes)
            reached = self._store.count_attacks(user_id, since) >= limits.attacks_before_block
            reason, minutes = "attacks", limits.block_minutes
        elif label == Label.off_topic:
            reached = self._store.off_topic_streak(user_id) >= limits.off_topic_before_pause
            reason, minutes = "off_topic", limits.pause_minutes
        else:
            return None
        if not reached:
            return None

        # Another session may have started a block meanwhile. Each block runs from now and the one that
        # ends last applies, so times never add up and a short pause never shortens a longer block.
        self._store.add_block(user_id, reason, now + timedelta(minutes=minutes))
        return self.current(user_id, now)
