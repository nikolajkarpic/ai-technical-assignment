"""Questions without a similar example."""

import sqlite3

from assistant.storage.store import Store


def test_newest_first(settings):
    store = Store(settings.database_path)
    assert store.list_gaps() == []
    store.add_gap("How old are the customers of [NAME_1]?", "words", "top-customers", 0.61)
    store.add_gap("Which day sells best?", "none", None, None)
    assert [(gap.question, gap.method, gap.closest, gap.similarity) for gap in store.list_gaps()] == [
        ("Which day sells best?", "none", None, None),
        ("How old are the customers of [NAME_1]?", "words", "top-customers", 0.61),
    ]
    assert len(store.list_gaps(limit=1)) == 1


def test_a_database_from_before_the_method_still_works(settings):
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.database_path)
    conn.executescript(
        """CREATE TABLE gaps (id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT NOT NULL, closest TEXT,
               similarity REAL, created_at TEXT NOT NULL);
           INSERT INTO gaps (question, created_at) VALUES ('Old?', '2026-12-22T10:00:00.000000+00:00');"""
    )
    conn.close()
    Store(settings.database_path).add_gap("New?", "words", None, None)
    gaps = Store(settings.database_path).list_gaps()  # opening it again changes nothing
    assert [(gap.question, gap.method) for gap in gaps] == [("New?", "words"), ("Old?", "none")]
