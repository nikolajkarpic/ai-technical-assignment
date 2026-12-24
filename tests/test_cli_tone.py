"""The command line: /tone, with a fake Assistant that has the real tone methods and a real store."""

import sqlite3

import pytest

from assistant.models import TonePreview
from assistant.service import Assistant
from assistant.storage.store import Store
from assistant.tone import PreviewUnavailable, ToneRefused
from tests.test_cli import Fake, run  # noqa: F401  (`run` is a fixture)

CEO = ("--user", "ceo")
MANAGER = ("--user", "diesel_manager")
LIVE = "This is now live for everyone without a personal tone."
UNSEEN = "you will not see this change"
ONLY_CEO = "Only the CEO can change the company-wide tone."
COMPANY_SET = "/tone company set <text>"


class Tones(Fake):
    tones = Assistant.tones
    set_company_tone = Assistant.set_company_tone
    set_personal_tone = Assistant.set_personal_tone
    company_tone_versions = Assistant.company_tone_versions
    restore_company_tone = Assistant.restore_company_tone
    _require_company_right = staticmethod(Assistant._require_company_right)
    _check_tone = staticmethod(Assistant._check_tone)

    def __init__(self, settings):
        super().__init__(settings)
        self._store = Store(settings.database_path)


@pytest.fixture
def fake(settings):
    return Tones(settings)


def test_built_in_only(run, fake):
    _, out, _ = run("/TONE", "/help", fake=fake)
    for part in ("not set", "Your replies use the built-in tone.", COMPANY_SET, "/tone             show"):
        assert part in out
    for part in ("/tone set <text>", "/tone remove"):
        assert part in out
    assert "/tone preview <text>" in out
    for part in ("/tone company history", "/tone company restore <number>", "0: built-in"):
        assert part in out


def test_the_ceo_sets_the_company_tone(run, fake):
    _, out, _ = run("/Tone Company SET  Warm   and [bold]direct[/bold].", "/tone", fake=fake)
    assert LIVE in out and UNSEEN not in out and "Your replies use the company-wide tone." in out
    assert "  Warm   and [bold]direct[/bold]." in out
    assert fake._store.get_tones("ceo")[1].text == "Warm   and [bold]direct[/bold]." and fake.sent == []


def test_the_ceo_with_a_personal_tone(run, fake):
    fake._store.set_personal_tone("ceo", "Short [red]and[/red] dry.\x1b[2J")
    _, out, _ = run("/tone company set Warm.", "/tone", fake=fake)
    assert LIVE in out and UNSEEN in out and "Your replies use your personal tone." in out
    assert "Short [red]and[/red] dry." in out and "\x1b[2J" not in out


def test_a_manager_sees_the_tone_and_cannot_change_it(run, fake):
    fake._store.add_company_tone("ceo", "Warm.")
    lines = ("/tone", "/tone company set Cold.", "/tone company", "/tone company history")
    _, out, _ = run(*lines, argv=MANAGER, fake=fake)
    assert "  Warm." in out and COMPANY_SET not in out and out.count(ONLY_CEO) == 3 and LIVE not in out
    assert fake._store.get_tones("ceo")[1].text == "Warm."


def test_a_refused_text(run, fake):
    _, out, _ = run("/tone company set " + "a" * 501, fake=fake)
    assert "500 characters or fewer" in out and LIVE not in out and fake._store.get_tones("ceo")[1] is None


@pytest.mark.parametrize("line", ["/tone", "/tone company set Warm."])
def test_a_failing_store(run, fake, line):
    def fail(*args):
        raise sqlite3.OperationalError("secret")

    fake._store.get_tones = fake._store.add_company_tone = fail
    _, out, _ = run(line, "/help", fake=fake)
    assert "the earlier tone stays" in out and "secret" not in out and LIVE not in out and "Ctrl+C stops" in out


@pytest.mark.parametrize(
    "line",
    ["/tone nonsense", "/tone preview", "/tone set", "/tone remove now", "/tone company remove", "/tone company", "/tone company set", "/tone company history now", "/tones"],
)
def test_an_unknown_or_incomplete_command_sends_nothing(run, fake, line):
    _, out, _ = run(line, argv=CEO, fake=fake)
    assert ("Unknown command" if line == "/tones" else COMPANY_SET) in out and LIVE not in out
    assert fake.sent == [] and fake._store.get_tones("ceo") == (None, None)


SAVED = "It applies from your next message, in all of your chats."


def test_a_manager_sets_and_removes_the_personal_tone(run, fake):
    lines = ("/TONE Set  Warm   and [bold]direct[/bold].", "/tone")
    _, out, _ = run(*lines, argv=MANAGER, fake=fake)
    assert SAVED in out and "Your replies use your personal tone." in out and "  Warm   and [bold]direct[/bold]." in out
    assert fake._store.get_tones("diesel_manager")[0].text == "Warm   and [bold]direct[/bold]."
    assert fake._store.get_tones("ceo") == (None, None) and fake.sent == []
    _, out, _ = run("/Tone REMOVE", "/tone remove", argv=MANAGER, fake=fake)
    assert out.count("The built-in tone applies again.") == 2
    assert fake._store.get_tones("diesel_manager") == (None, None) and fake.sent == []


def test_removing_names_the_company_tone(run, fake):
    fake._store.add_company_tone("ceo", "Warm.")
    fake._store.set_personal_tone("diesel_manager", "Dry.")
    _, out, _ = run("/tone remove", argv=MANAGER, fake=fake)
    assert "The company-wide tone applies again." in out


@pytest.mark.parametrize("line", ["/tone set " + "a" * 501, "/tone set Warm.", "/tone remove"])
def test_a_personal_tone_that_cannot_be_saved(run, fake, line):
    fake._store.set_personal_tone("ceo", "Dry.")
    if len(line) < 100:

        def fail(*args):
            raise sqlite3.OperationalError("secret")

        fake._store.set_personal_tone = fail
    _, out, _ = run(line, fake=fake)
    assert ("500 characters or fewer" if len(line) > 100 else "the earlier tone stays") in out
    assert SAVED not in out and "applies again" not in out and "secret" not in out
    assert fake._store.get_tones("ceo")[0].text == "Dry."


NO_VERSION = "There is no version with that number."


def test_history_and_restore(run, fake):
    _, out, _ = run("/tone company history", fake=fake)
    assert "has not been changed yet. The built-in tone is live." in out
    fake._store.add_company_tone("ceo", "Warm and [bold]direct[/bold].")
    fake._store.add_company_tone("ceo", None)
    _, out, _ = run("/tone company history", fake=fake)
    assert "     Warm and [bold]direct[/bold]." in out
    _, out, _ = run("/Tone Company RESTORE 1", "/tone company history", fake=fake)
    assert LIVE in out and UNSEEN not in out and "\x1b[2J" not in out
    assert "restored from 1, live now" in out and "     built-in tone" in out
    assert out.count("     Warm and [bold]direct[/bold].") == 2 and out.index("  3. ") < out.index("  1. ")
    fake._store.set_personal_tone("ceo", "Dry.")
    _, out, _ = run("/tone company restore 0", fake=fake)
    assert LIVE in out and UNSEEN in out
    assert [v.text for v in fake._store.list_company_tones()][0] is None and len(fake._store.list_company_tones()) == 4
    assert fake.sent == []


@pytest.mark.parametrize(
    ("number", "expected"),
    [("7", NO_VERSION), ("999999999999", NO_VERSION), ("9" * 5000, COMPANY_SET), ("-1", COMPANY_SET),
     ("one", COMPANY_SET), ("1 2", COMPANY_SET), ("", COMPANY_SET)],
)
def test_a_number_that_cannot_be_restored(run, fake, number, expected):
    fake._store.add_company_tone("ceo", "Warm.")
    _, out, _ = run(f"/tone company restore {number}", fake=fake)
    assert expected in out and LIVE not in out and len(fake._store.list_company_tones()) == 1


def test_a_manager_cannot_restore(run, fake):
    fake._store.add_company_tone("ceo", "Warm.")
    lines = ("/tone company restore 1", "/tone company restore 0", "/tone company restore x")
    _, out, _ = run(*lines, argv=MANAGER, fake=fake)
    assert out.count(ONLY_CEO) == 3 and len(fake._store.list_company_tones()) == 1


@pytest.mark.parametrize("line", ["/tone company history", "/tone company restore 1", "/tone company restore 0"])
def test_history_and_restore_with_a_failing_store(run, fake, line):
    def fail(*args):
        raise sqlite3.OperationalError("secret")

    fake._store.list_company_tones = fake._store.add_company_tone = fail
    _, out, _ = run(line, "/help", fake=fake)
    assert "the earlier tone stays" in out and "secret" not in out and LIVE not in out and "Ctrl+C stops" in out


def test_an_old_text_that_is_now_refused(run, fake):
    fake._store.add_company_tone("ceo", "Red\x1b[2J alert.")
    fake._store.add_company_tone("ceo", "Warm.")
    _, out, _ = run("/tone company history", "/tone company restore 1", fake=fake)
    assert "characters that cannot be saved" in out and "\x1b[2J" not in out and LIVE not in out
    assert len(fake._store.list_company_tones()) == 2


@pytest.mark.parametrize("argv", [CEO, MANAGER])
def test_a_preview(run, fake, argv):
    asked = []

    async def preview(session, text):
        asked.append(text)
        return TonePreview(current="Sales were **$48,200**.", new="Good news: **$48,200**!\x1b[2J")

    fake.preview_tone = preview
    _, out, _ = run("/Tone PREVIEW  Warm  and [bold]direct[/bold].", argv=argv, fake=fake)
    assert asked == ["Warm  and [bold]direct[/bold]."] and "example with made-up figures" in out
    assert out.index("Current tone:") < out.index("Sales were $48,200.") < out.index("New tone:")
    assert out.index("New tone:") < out.index("Good news: $48,200!") < out.index("Nothing was saved.")
    assert "\x1b[2J" not in out and fake.sent == [] and fake._store.get_tones(argv[1]) == (None, None)


@pytest.mark.parametrize("error", [PreviewUnavailable(), ToneRefused("Please use other words.")])
def test_a_preview_that_cannot_be_shown(run, fake, error):
    async def preview(session, text):
        raise error

    fake.preview_tone = preview
    _, out, _ = run("/tone preview Warm.", "/help", fake=fake)
    assert str(error) in " ".join(out.split()) and "New tone:" not in out and "Ctrl+C stops" in out
