"""Questions without a similar example."""

from assistant.storage.store import Store


def test_newest_first(settings):
    store = Store(settings.database_path)
    assert store.list_gaps() == []
    store.add_gap("How old are the customers of [NAME_1]?", "top-customers", 0.61)
    store.add_gap("Which day sells best?", None, None)
    assert [(gap.question, gap.closest, gap.similarity) for gap in store.list_gaps()] == [
        ("Which day sells best?", None, None), ("How old are the customers of [NAME_1]?", "top-customers", 0.61),
    ]
    assert len(store.list_gaps(limit=1)) == 1
