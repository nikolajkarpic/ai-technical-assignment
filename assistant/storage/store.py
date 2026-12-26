"""Chats, reports, deletion requests, preferences, memory, tones, ratings, suggestions and safety counters in one SQLite file.

Every read and delete filters by `user_id` in the SQL itself, for the CEO too. Something that belongs to
another user gives exactly the same result as something that does not exist.
"""

import json
import re
import sqlite3
import unicodedata
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from assistant.models import (
    AnswerFormat,
    ChatInfo,
    Depth,
    Label,
    MemoryItem,
    PendingDeletion,
    Preferences,
    Rating,
    Report,
    ReportInfo,
    Scope,
    Suggestion,
    Tone,
    ToneVersion,
)

# AUTOINCREMENT: the number of a deleted report is never given to a new one.
# reports.version_of is not a foreign key: it keeps its value when the earlier report is deleted.
# blocks.last_event_id is the user's newest safety event when the block started.
# offers has one row for each user and kind, so a second offer is impossible.
# suggestions.question_key is the question without capitals and punctuation.
# memories.kind has no check: a new kind needs no migration, and the core does not use one that it does not know.
# company_tones rows are only added. The highest version is live, and a NULL text is the built-in tone.
_STYLE_CHECK = """CHECK (
        (kind = 'format' AND value IN ('table', 'bullets', 'text'))
        OR (kind = 'depth' AND value IN ('short', 'standard', 'detailed'))
    )"""
_CAN_RATE = "can_rate INTEGER NOT NULL DEFAULT 0 CHECK (can_rate IN (0, 1))"
_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS chats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    brands TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL REFERENCES chats (id),
    turn_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    text TEXT NOT NULL,
    model_history TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    {_CAN_RATE}
);
CREATE INDEX IF NOT EXISTS messages_by_chat ON messages (chat_id);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    chat_id INTEGER NOT NULL REFERENCES chats (id),
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    version_of INTEGER,
    incomplete INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deletion_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    chat_id INTEGER NOT NULL REFERENCES chats (id),
    report_ids TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'deleted', 'cancelled')),
    created_at TEXT NOT NULL,
    answered_at TEXT
);
CREATE TABLE IF NOT EXISTS gaps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    method TEXT NOT NULL,
    closest TEXT,
    similarity REAL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS safety_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    label TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS blocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (reason IN ('attacks', 'off_topic')),
    ends_at TEXT NOT NULL,
    last_event_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS preferences (
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, kind),
    {_STYLE_CHECK}
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL CHECK (text != ''),
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, kind, text)
);
CREATE TABLE IF NOT EXISTS style_requests (
    turn_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    user_id TEXT NOT NULL,
    value TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (turn_id, kind),
    {_STYLE_CHECK}
);
CREATE TABLE IF NOT EXISTS offers (
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, kind),
    {_STYLE_CHECK}
);
CREATE TABLE IF NOT EXISTS company_tones (
    version INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT CHECK (length(text) BETWEEN 1 AND 500),
    user_id TEXT NOT NULL,
    restored_from INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS personal_tones (
    user_id TEXT NOT NULL PRIMARY KEY,
    text TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 500),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('example', 'test')),
    question TEXT NOT NULL,
    question_key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'approved', 'rejected', 'withdrawn')),
    decided_before INTEGER NOT NULL DEFAULT 0 CHECK (decided_before IN (0, 1)),
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_suggestion ON suggestions (kind, question_key) WHERE status = 'open';
CREATE TABLE IF NOT EXISTS ratings (
    turn_id TEXT NOT NULL PRIMARY KEY,
    user_id TEXT NOT NULL,
    code TEXT,
    rating TEXT NOT NULL CHECK (rating IN ('good', 'bad')),
    comment TEXT NOT NULL DEFAULT '',
    queries TEXT NOT NULL DEFAULT '[]',
    suggestion_id INTEGER REFERENCES suggestions (id),
    created_at TEXT NOT NULL
);
"""


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    status: str
    created_at: datetime
    answer_id: str | None = None  # set only if the answer can be rated
    rating: Rating | None = None


class Gap(BaseModel):
    """A question without a similar example in the Golden Bucket."""

    question: str
    method: str  # of the search: "words" misses more than "meaning"
    closest: str | None
    similarity: float | None
    created_at: datetime


def _time_text(moment: datetime) -> str:
    """UTC with a fixed length, so that comparing the texts compares the times."""
    if moment.tzinfo is None:
        raise ValueError("the time needs a time zone")
    return moment.astimezone(UTC).isoformat(timespec="microseconds")


def _now() -> str:
    return _time_text(datetime.now(UTC))


def _access(scope: Scope) -> str:
    """The scope's access as text: `null` for all brands, otherwise a sorted list."""
    return json.dumps(None if scope.all_brands else sorted(set(scope.brands)))


def _normalize(text: str) -> str:
    """Ignore case in every alphabet, the two ways to write é, and line breaks."""
    folded = unicodedata.normalize("NFC", text).casefold()
    return " ".join(unicodedata.normalize("NFC", folded).split())


def _question_key(question: str) -> str:
    """The question without capitals and punctuation, to find ratings of the same question.

    Punctuation that can change the meaning stays, because merging two different questions would hide one: symbols and
    `%&#@*/_`, everything inside a number ("2.5", "2025-01"), and a sign before one ("-5%", ".5", "!= 5").
    """
    text = _normalize(question)

    def matters(position: int, char: str) -> bool:
        if not unicodedata.category(char).startswith("P") or char in "%‰&#@*/_":
            return True
        before, after = text[:position][-1:], text[position + 1 :].lstrip("-–.")[:1]
        if before.isdigit() and text[position + 1 : position + 2].isdigit():
            return True
        number_follows = after.isdigit() or (after and unicodedata.category(after).startswith("S"))
        return char in "-–.!" and bool(number_follows) and not before.isalnum()

    key = " ".join("".join(char if matters(i, char) else " " for i, char in enumerate(text)).split())
    return key or text  # only punctuation


def _phrase_pattern(text: str) -> re.Pattern[str] | None:
    """The exact words. A letter or digit at either end must not continue in a longer word.

    Everything else, including `_` and `-`, separates words. None for blank text.
    """
    phrase = _normalize(text)
    if not phrase:
        return None
    before = r"(?<![^\W_])" if phrase[0].isalnum() else ""
    after = r"(?![^\W_])" if phrase[-1].isalnum() else ""
    return re.compile(before + re.escape(phrase) + after)


def _own_reports(conn: sqlite3.Connection, user_id: str, ids_json: str) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT *, id AS report_id FROM reports
           WHERE user_id = ? AND id IN (SELECT value FROM json_each(?))
           ORDER BY id DESC""",
        (user_id, ids_json),
    ).fetchall()


def _require_chat(conn: sqlite3.Connection, user_id: str, chat_id: int) -> None:
    if not conn.execute("SELECT 1 FROM chats WHERE id = ? AND user_id = ?", (chat_id, user_id)).fetchone():
        raise LookupError("no such chat")


def _preferences(conn: sqlite3.Connection, user_id: str) -> Preferences:
    rows = conn.execute("SELECT kind, value FROM preferences WHERE user_id = ?", (user_id,))
    return Preferences(**{row["kind"]: row["value"] for row in rows})


def _memories(conn: sqlite3.Connection, user_id: str) -> list[MemoryItem]:
    rows = conn.execute("SELECT id, kind, text, updated_at FROM memories WHERE user_id = ? ORDER BY id", (user_id,))
    return [MemoryItem(**row) for row in rows]


def _add_company_tone(
    conn: sqlite3.Connection, user_id: str, text: str | None, restored_from: int | None = None
) -> int:
    return conn.execute(
        "INSERT INTO company_tones (text, user_id, restored_from, created_at) VALUES (?, ?, ?, ?)",
        (text, user_id, restored_from, _now()),
    ).lastrowid


def _suggest(conn: sqlite3.Connection, kind: Literal["example", "test"], question: str) -> int | None:
    """The open suggestion for this question, or a new one. None: such an example was already decided on."""
    key = _question_key(question)
    earlier = conn.execute(
        "SELECT id, status FROM suggestions WHERE kind = ? AND question_key = ? AND status != 'withdrawn'", (kind, key)
    ).fetchall()
    for row in earlier:
        if row["status"] == "open":
            return row["id"]
    if earlier and kind == "example":
        return None
    return conn.execute(
        """INSERT INTO suggestions (kind, question, question_key, decided_before, created_at)
           VALUES (?, ?, ?, ?, ?)""",
        (kind, question, key, bool(earlier), _now()),
    ).lastrowid


def _suggestion(conn: sqlite3.Connection, row: sqlite3.Row) -> Suggestion:
    ratings = conn.execute(
        "SELECT code, comment, queries FROM ratings WHERE suggestion_id = ? ORDER BY created_at, rowid", (row["id"],)
    ).fetchall()
    return Suggestion(
        **row,
        number=row["id"],
        queries=json.loads(ratings[-1]["queries"]) if ratings else [],
        codes=[rating["code"] for rating in ratings],
        comments=[rating["comment"] for rating in ratings if rating["comment"]],
        count=len(ratings),
    )


def _cancel(conn: sqlite3.Connection, user_id: str, request_id: int | None = None) -> bool:
    cursor = conn.execute(
        """UPDATE deletion_requests SET status = 'cancelled', answered_at = :now
           WHERE user_id = :user_id AND status = 'pending' AND (:id IS NULL OR id = :id)""",
        {"now": _now(), "user_id": user_id, "id": request_id},
    )
    return cursor.rowcount > 0


class Store:
    """Each call opens its own short connection, so any thread may use the same Store."""

    def __init__(self, path: Path):
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            if "method" not in {column["name"] for column in conn.execute("PRAGMA table_info(gaps)")}:
                # A database from before this column was added.
                conn.execute("ALTER TABLE gaps ADD COLUMN method TEXT NOT NULL DEFAULT 'none'")
            if "can_rate" not in {column["name"] for column in conn.execute("PRAGMA table_info(messages)")}:
                # Answers from before this column cannot be rated.
                conn.execute(f"ALTER TABLE messages ADD COLUMN {_CAN_RATE}")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """All or nothing. IMMEDIATE makes a second writer wait here, before it reads anything."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn  # after an exception, closing the connection rolls back
            conn.execute("COMMIT")

    # Chats

    def create_chat(self, scope: Scope, title: str = "New chat") -> ChatInfo:
        now = _now()
        with self._transaction() as conn:
            chat_id = conn.execute(
                "INSERT INTO chats (user_id, title, brands, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (scope.user_id, title, _access(scope), now, now),
            ).lastrowid
        return ChatInfo(chat_id=chat_id, title=title, created_at=now, updated_at=now)

    def set_chat_title(self, user_id: str, chat_id: int, title: str) -> None:
        with self._transaction() as conn:
            _require_chat(conn, user_id, chat_id)
            conn.execute("UPDATE chats SET title = ? WHERE id = ? AND user_id = ?", (title, chat_id, user_id))

    def list_chats(self, user_id: str, limit: int = 20) -> list[ChatInfo]:
        """Newest activity first. Chats without messages are left out."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT *, id AS chat_id FROM chats
                   WHERE user_id = ? AND EXISTS (SELECT 1 FROM messages WHERE messages.chat_id = chats.id)
                   ORDER BY updated_at DESC, id DESC LIMIT ?""",
                (user_id, limit),
            ).fetchall()
        return [ChatInfo(**row) for row in rows]

    def get_chat(self, user_id: str, chat_id: int) -> ChatInfo | None:
        if chat_id >= 2**63:  # a typed number too large for SQLite
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT *, id AS chat_id FROM chats WHERE id = ? AND user_id = ?", (chat_id, user_id)
            ).fetchone()
        return ChatInfo(**row) if row else None

    def same_brands(self, scope: Scope, chat_id: int) -> bool:
        """Whether the user's chat was held with exactly the access the user has now."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM chats WHERE id = ? AND user_id = ? AND brands = ?",
                (chat_id, scope.user_id, _access(scope)),
            ).fetchone()
        return row is not None

    def add_message(
        self,
        user_id: str,
        chat_id: int,
        turn_id: str,
        role: str,
        text: str,
        status: str = "ok",
        model_history: str | None = None,
        can_rate: bool = False,
    ) -> None:
        now = _now()
        with self._transaction() as conn:
            _require_chat(conn, user_id, chat_id)
            conn.execute(
                """INSERT INTO messages (chat_id, turn_id, role, text, model_history, status, created_at, can_rate)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (chat_id, turn_id, role, text, model_history, status, now, can_rate),
            )
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ? AND user_id = ?", (now, chat_id, user_id))

    def list_messages(self, user_id: str, chat_id: int) -> list[Message]:
        # A cancelled deletion can have the same turn_id as the answer after it, so can_rate decides.
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT messages.*, IIF(can_rate, messages.turn_id, NULL) AS answer_id, ratings.rating
                   FROM messages JOIN chats ON chats.id = messages.chat_id
                   LEFT JOIN ratings ON can_rate AND ratings.turn_id = messages.turn_id
                     AND ratings.user_id = chats.user_id
                   WHERE chats.id = ? AND chats.user_id = ? ORDER BY messages.id""",
                (chat_id, user_id),
            ).fetchall()
        return [Message(**row) for row in rows]

    def model_history(self, user_id: str, chat_id: int, limit: int) -> list[str]:
        """The last `limit` stored model histories, oldest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT messages.model_history FROM messages JOIN chats ON chats.id = messages.chat_id
                   WHERE chats.id = ? AND chats.user_id = ? AND messages.model_history IS NOT NULL
                   ORDER BY messages.id DESC LIMIT ?""",
                (chat_id, user_id, limit),
            ).fetchall()
        return [row["model_history"] for row in reversed(rows)]

    # Preferences: the answer style. No row means the standard style

    def get_preferences(self, user_id: str) -> Preferences:
        with self._connect() as conn:
            return _preferences(conn, user_id)

    def set_preference(
        self, user_id: str, kind: Literal["format", "depth"], value: AnswerFormat | Depth | None
    ) -> Preferences:
        """Save one, or reset it with None. Returns all that apply now. The table refuses any other value."""
        with self._transaction() as conn:
            if value is None:
                conn.execute("DELETE FROM preferences WHERE user_id = ? AND kind = ?", (user_id, kind))
            else:
                conn.execute(
                    """INSERT INTO preferences (user_id, kind, value, updated_at) VALUES (?, ?, ?, ?)
                       ON CONFLICT (user_id, kind)
                       DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
                    (user_id, kind, value, _now()),
                )
            return _preferences(conn, user_id)

    # Memory. The texts are checked by the caller.

    def list_memories(self, user_id: str) -> list[MemoryItem]:
        with self._connect() as conn:
            return _memories(conn, user_id)

    def save_memory(
        self, user_id: str, kind: str, text: str, limit: int, replaces: int | None = None
    ) -> MemoryItem | None:
        """Save a text, or put it in the place of `replaces`. A text that is already there is not saved twice.

        None: the user already has `limit` items of this kind. Raises LookupError if `replaces` is not an item of
        this user and kind.
        """
        mine = "user_id = ? AND kind = ?"
        with self._transaction() as conn:
            if replaces is not None:
                if not 0 < replaces < 2**63 or not conn.execute(  # a number too large for SQLite
                    f"SELECT 1 FROM memories WHERE {mine} AND id = ?", (user_id, kind, replaces)
                ).fetchone():
                    raise LookupError("no such item")
                conn.execute(f"DELETE FROM memories WHERE {mine} AND text = ? AND id != ?", (user_id, kind, text, replaces))
                conn.execute("UPDATE memories SET text = ?, updated_at = ? WHERE id = ?", (text, _now(), replaces))
            elif not conn.execute(f"SELECT 1 FROM memories WHERE {mine} AND text = ?", (user_id, kind, text)).fetchone():
                if conn.execute(f"SELECT COUNT(*) FROM memories WHERE {mine}", (user_id, kind)).fetchone()[0] >= limit:
                    return None
                conn.execute(
                    "INSERT INTO memories (user_id, kind, text, updated_at) VALUES (?, ?, ?, ?)",
                    (user_id, kind, text, _now()),
                )
            return next(item for item in _memories(conn, user_id) if (item.kind, item.text) == (kind, text))

    def forget_memories(self, user_id: str, ids: Sequence[int]) -> list[int]:
        """Returns the numbers that were the user's and are gone now."""
        with self._transaction() as conn:
            gone = [item.id for item in _memories(conn, user_id) if item.id in ids]
            conn.executemany("DELETE FROM memories WHERE user_id = ? AND id = ?", [(user_id, id) for id in gone])
            return gone

    def forget_everything(self, user_id: str) -> None:
        """All items, the saved format and depth, and the counted style requests. Offers already made stay made."""
        with self._transaction() as conn:
            for table in ("memories", "preferences", "style_requests"):
                conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))

    # Tones. The texts are checked by the caller; the tables check only the length.

    def get_tones(self, user_id: str) -> tuple[Tone | None, Tone | None]:
        """The user's personal tone and the live company-wide one."""
        with self._connect() as conn:
            # One statement, so both come from the same moment.
            rows = conn.execute(
                """SELECT NULL AS version, text, updated_at FROM personal_tones WHERE user_id = ?
                   UNION ALL
                   SELECT * FROM (SELECT version, text, created_at FROM company_tones ORDER BY version DESC LIMIT 1)""",
                (user_id,),
            ).fetchall()
        personal = company = None
        for row in rows:
            if row["version"] is None:
                personal = Tone(**row)
            elif row["text"] is not None:
                company = Tone(**row)
        return personal, company

    def set_personal_tone(self, user_id: str, text: str | None) -> None:
        """None removes it."""
        with self._transaction() as conn:
            if text is None:
                conn.execute("DELETE FROM personal_tones WHERE user_id = ?", (user_id,))
            else:
                conn.execute(
                    """INSERT INTO personal_tones (user_id, text, updated_at) VALUES (?, ?, ?)
                       ON CONFLICT (user_id) DO UPDATE SET text = excluded.text, updated_at = excluded.updated_at""",
                    (user_id, text, _now()),
                )

    def add_company_tone(self, user_id: str, text: str | None) -> int:
        """A new live version. None goes back to the built-in tone."""
        with self._transaction() as conn:
            return _add_company_tone(conn, user_id, text)

    def list_company_tones(self) -> list[ToneVersion]:
        """Newest first."""
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM company_tones ORDER BY version DESC").fetchall()
        return [ToneVersion(**row, live=not index) for index, row in enumerate(rows)]

    def restore_company_tone(self, user_id: str, version: int) -> int | None:
        """Add the text of an earlier version as a new one. None: no such version."""
        if version >= 2**63:  # a typed number too large for SQLite
            return None
        with self._transaction() as conn:
            row = conn.execute("SELECT text FROM company_tones WHERE version = ?", (version,)).fetchone()
            return _add_company_tone(conn, user_id, row["text"], version) if row else None

    def count_style_request(
        self, user_id: str, turn_id: str, kind: Literal["format", "depth"], value: AnswerFormat | Depth
    ) -> None:
        """A style for one answer only. One message counts once for each kind, with the last value."""
        with self._transaction() as conn:
            conn.execute(
                """INSERT INTO style_requests (turn_id, kind, user_id, value, created_at) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT (turn_id, kind) DO UPDATE SET value = excluded.value WHERE user_id = excluded.user_id""",
                (turn_id, kind, user_id, value, _now()),
            )

    def add_offer(
        self, user_id: str, kind: Literal["format", "depth"], value: AnswerFormat | Depth, limit: int
    ) -> bool:
        """Record the user's only offer about this kind, once `limit` messages asked for the value.

        True: recorded by this call, so the caller must show it.
        """
        with self._transaction() as conn:
            cursor = conn.execute(
                """INSERT OR IGNORE INTO offers (user_id, kind, value, created_at)
                   SELECT :user_id, :kind, :value, :now
                   WHERE (SELECT COUNT(*) FROM style_requests
                          WHERE user_id = :user_id AND kind = :kind AND value = :value) >= :limit""",
                {"user_id": user_id, "kind": kind, "value": value, "now": _now(), "limit": limit},
            )
            return cursor.rowcount == 1

    # Ratings

    def rate(
        self,
        user_id: str,
        answer_id: str,
        rating: Rating | None,
        comment: str = "",
        code: str | None = None,
        question: str | None = None,
        queries: Sequence[str] = (),
    ) -> bool:
        """Save the rating of an answer, replace it, or remove it with None, and keep the suggestions in step.

        `comment` and `question` must be masked. `queries` are those that worked. Without a question, which comes
        from the trace together with the code, there is no suggestion.
        False: no such answer, not the user's, or it cannot be rated.
        """
        with self._transaction() as conn:
            if not conn.execute(
                """SELECT 1 FROM messages JOIN chats ON chats.id = messages.chat_id
                   WHERE messages.turn_id = ? AND chats.user_id = ? AND messages.can_rate""",
                (answer_id, user_id),
            ).fetchone():
                return False
            old = conn.execute(
                "SELECT rating, suggestion_id FROM ratings WHERE turn_id = ? AND user_id = ?", (answer_id, user_id)
            ).fetchone()
            if old and old["rating"] == rating:  # only the comment changes, also if the suggestion is decided
                conn.execute(
                    "UPDATE ratings SET comment = ?, created_at = ? WHERE turn_id = ? AND user_id = ?",
                    (comment, _now(), answer_id, user_id),
                )
                return True
            if rating is None:
                conn.execute("DELETE FROM ratings WHERE turn_id = ? AND user_id = ?", (answer_id, user_id))
            else:
                good, suggestion_id = rating == "good", None
                kept = list(queries) if good else []
                if question and (kept or not good):
                    suggestion_id = _suggest(conn, "example" if good else "test", question)
                # An earlier code stays if the record is no longer in the trace file.
                conn.execute(
                    """INSERT INTO ratings (turn_id, user_id, code, rating, comment, queries, suggestion_id, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT (turn_id) DO UPDATE SET code = COALESCE(excluded.code, code),
                         rating = excluded.rating, comment = excluded.comment, queries = excluded.queries,
                         suggestion_id = excluded.suggestion_id, created_at = excluded.created_at""",
                    (answer_id, user_id, code, rating, comment, json.dumps(kept), suggestion_id, _now()),
                )
            if old:  # it no longer counts for its earlier suggestion
                conn.execute(
                    """UPDATE suggestions SET status = 'withdrawn' WHERE id = ? AND status = 'open'
                       AND NOT EXISTS (SELECT 1 FROM ratings WHERE suggestion_id = suggestions.id)""",
                    (old["suggestion_id"],),
                )
        return True

    # For the developer commands `trace` and `stats`, so of all users

    def get_rating(self, answer_id: str) -> tuple[Rating, str] | None:
        """The rating of an answer and its masked comment."""
        with self._connect() as conn:
            row = conn.execute("SELECT rating, comment FROM ratings WHERE turn_id = ?", (answer_id,)).fetchone()
        return (row["rating"], row["comment"]) if row else None

    def count_ratings(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute("SELECT rating, COUNT(*) AS number FROM ratings GROUP BY rating").fetchall()
        return {"good": 0, "bad": 0} | {row["rating"]: row["number"] for row in rows}

    # Suggestions, for the person who decides on them. Of all users, and without saying who rated

    def list_suggestions(self) -> list[Suggestion]:
        """The open ones, oldest first."""
        with self._transaction() as conn:  # so that no rating changes between the two reads
            rows = conn.execute("SELECT * FROM suggestions WHERE status = 'open' ORDER BY id").fetchall()
            return [_suggestion(conn, row) for row in rows]

    def get_suggestion(self, number: int) -> Suggestion | None:
        """In any status."""
        if number >= 2**63:  # a typed number too large for SQLite
            return None
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM suggestions WHERE id = ?", (number,)).fetchone()
            return _suggestion(conn, row) if row else None

    def close_suggestion(self, number: int, status: Literal["approved", "rejected"]) -> bool:
        """False: not open, for example because its last rating was removed meanwhile."""
        if number >= 2**63:
            return False
        with self._transaction() as conn:
            cursor = conn.execute(
                "UPDATE suggestions SET status = ?, decided_at = ? WHERE id = ? AND status = 'open'",
                (status, _now(), number),
            )
        return cursor.rowcount > 0

    # Gaps in the Golden Bucket. Without the user: analysts need the question, not who asked it

    def add_gap(self, question: str, method: str, closest: str | None, similarity: float | None) -> None:
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO gaps (question, method, closest, similarity, created_at) VALUES (?, ?, ?, ?, ?)",
                (question, method, closest, similarity, _now()),
            )

    def list_gaps(self, limit: int = 50) -> list[Gap]:
        """Newest first."""
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM gaps ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [Gap(**row) for row in rows]

    # Reports: insert and delete only, never update

    def save_report(
        self,
        user_id: str,
        chat_id: int,
        title: str,
        text: str,
        version_of: int | None = None,
        incomplete: bool = False,
    ) -> ReportInfo:
        now = _now()
        with self._transaction() as conn:
            _require_chat(conn, user_id, chat_id)
            if version_of is not None and not _own_reports(conn, user_id, json.dumps([version_of])):
                raise LookupError("no such report")
            report_id = conn.execute(
                """INSERT INTO reports (user_id, chat_id, title, text, version_of, incomplete, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (user_id, chat_id, title, text, version_of, incomplete, now),
            ).lastrowid
        return ReportInfo(report_id=report_id, title=title, created_at=now, incomplete=incomplete)

    def list_reports(self, user_id: str, limit: int = 50) -> list[ReportInfo]:
        """Newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT *, id AS report_id FROM reports WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [ReportInfo(**row) for row in rows]

    def find_reports(
        self,
        user_id: str,
        text: str | None = None,
        chat_id: int | None = None,
        report_ids: list[int] | None = None,
    ) -> list[ReportInfo]:
        """The user's reports that match exactly one criterion, newest first, without a limit."""
        if sum(value is not None for value in (text, chat_id, report_ids)) != 1:
            raise ValueError("give exactly one of text, chat_id, report_ids")
        # ponytail: matched in Python, because SQLite ignores case for ASCII only. Reads all of one user's
        # reports; use a full-text index if a user ever has many thousands.
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT *, id AS report_id FROM reports WHERE user_id = ? ORDER BY id DESC", (user_id,)
            ).fetchall()
        if text is not None:
            pattern = _phrase_pattern(text)
            rows = [
                row
                for row in rows
                if pattern and any(pattern.search(_normalize(row[column])) for column in ("title", "text"))
            ]
        elif chat_id is not None:
            rows = [row for row in rows if row["chat_id"] == chat_id]
        else:
            rows = [row for row in rows if row["report_id"] in report_ids]
        return [ReportInfo(**row) for row in rows]

    def reports_of_other_brands(self, scope: Scope) -> set[int]:
        """The numbers of the user's reports from chats held with other access than the user has now."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT reports.id FROM reports JOIN chats ON chats.id = reports.chat_id
                   WHERE reports.user_id = ? AND chats.brands != ?""",
                (scope.user_id, _access(scope)),
            ).fetchall()
        return {row["id"] for row in rows}

    def get_report(self, user_id: str, report_id: int) -> Report | None:
        with self._connect() as conn:
            rows = _own_reports(conn, user_id, json.dumps([report_id]))
        return Report(**rows[0]) if rows else None

    # Deletion

    def create_deletion(self, user_id: str, chat_id: int, report_ids: list[int]) -> PendingDeletion | None:
        """Store the exact list to confirm. Cancels the user's earlier request, even if nothing is left."""
        with self._transaction() as conn:
            _require_chat(conn, user_id, chat_id)
            _cancel(conn, user_id)
            reports = [ReportInfo(**row) for row in _own_reports(conn, user_id, json.dumps(report_ids))]
            if not reports:
                return None
            request_id = conn.execute(
                """INSERT INTO deletion_requests (user_id, chat_id, report_ids, status, created_at)
                   VALUES (?, ?, ?, 'pending', ?)""",
                (user_id, chat_id, json.dumps([report.report_id for report in reports]), _now()),
            ).lastrowid
        return PendingDeletion(request_id=request_id, reports=reports)

    def get_pending(self, user_id: str, request_id: int) -> PendingDeletion | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT report_ids FROM deletion_requests WHERE id = ? AND user_id = ? AND status = 'pending'",
                (request_id, user_id),
            ).fetchone()
            reports = _own_reports(conn, user_id, row["report_ids"]) if row else []
        if not reports:
            return None
        return PendingDeletion(request_id=request_id, reports=[ReportInfo(**report) for report in reports])

    def confirm_deletion(self, user_id: str, request_id: int) -> list[ReportInfo]:
        """Delete exactly the stored reports, once. Returns the reports really deleted."""
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT report_ids FROM deletion_requests WHERE id = ? AND user_id = ? AND status = 'pending'",
                (request_id, user_id),
            ).fetchone()
            reports = _own_reports(conn, user_id, row["report_ids"]) if row else []
            if row:
                conn.execute(
                    "DELETE FROM reports WHERE user_id = ? AND id IN (SELECT value FROM json_each(?))",
                    (user_id, row["report_ids"]),
                )
                conn.execute(
                    "UPDATE deletion_requests SET status = 'deleted', answered_at = ? WHERE id = ? AND user_id = ?",
                    (_now(), request_id, user_id),
                )
        return [ReportInfo(**report) for report in reports]

    def cancel_pending(self, user_id: str, request_id: int | None = None) -> bool:
        """Cancel one request, or all pending ones of the user. Whether anything was cancelled."""
        with self._transaction() as conn:
            return _cancel(conn, user_id, request_id)

    # Safety counters
    #
    # The caller records every checked message with add_safety_event, then compares count_attacks and
    # off_topic_streak with its limits. At a limit it calls add_block with the reason "attacks" or
    # "off_topic". That block uses up the events so far for its own reason: the counter restarts at 0, so
    # the user is not blocked again when the block ends. The other counter is not affected.

    def add_safety_event(self, user_id: str, label: Label, now: datetime | None = None) -> None:
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO safety_events (user_id, label, created_at) VALUES (?, ?, ?)",
                (user_id, Label(label).value, _time_text(now) if now else _now()),
            )

    def count_attacks(self, user_id: str, since: datetime) -> int:
        """Malicious events at or after `since` that have not led to an "attacks" block yet."""
        with self._connect() as conn:
            return conn.execute(
                """SELECT COUNT(*) FROM safety_events
                   WHERE user_id = :user_id AND label = 'malicious' AND created_at >= :since
                     AND id > (SELECT COALESCE(MAX(last_event_id), 0) FROM blocks
                               WHERE user_id = :user_id AND reason = 'attacks')""",
                {"user_id": user_id, "since": _time_text(since)},
            ).fetchone()[0]

    def off_topic_streak(self, user_id: str) -> int:
        """Off-topic events since the last allowed event or "off_topic" block, whichever is later."""
        with self._connect() as conn:
            return conn.execute(
                """SELECT COUNT(*) FROM safety_events
                   WHERE user_id = :user_id AND label = 'off_topic'
                     AND id > (SELECT COALESCE(MAX(id), 0) FROM safety_events
                               WHERE user_id = :user_id AND label = 'allowed')
                     AND id > (SELECT COALESCE(MAX(last_event_id), 0) FROM blocks
                               WHERE user_id = :user_id AND reason = 'off_topic')""",
                {"user_id": user_id},
            ).fetchone()[0]

    def add_block(self, user_id: str, reason: str, ends_at: datetime) -> None:
        """`reason` is "attacks" or "off_topic"."""
        with self._transaction() as conn:
            conn.execute(
                """INSERT INTO blocks (user_id, reason, ends_at, last_event_id)
                   SELECT :user_id, :reason, :ends_at, COALESCE(MAX(id), 0)
                   FROM safety_events WHERE user_id = :user_id""",
                {"user_id": user_id, "reason": reason, "ends_at": _time_text(ends_at)},
            )

    def active_block(self, user_id: str, now: datetime) -> tuple[str, datetime] | None:
        """The reason and end of the block that ends last."""
        with self._connect() as conn:
            row = conn.execute(
                """SELECT reason, ends_at FROM blocks WHERE user_id = ? AND ends_at > ?
                   ORDER BY ends_at DESC LIMIT 1""",
                (user_id, _time_text(now)),
            ).fetchone()
        return (row["reason"], datetime.fromisoformat(row["ends_at"])) if row else None
