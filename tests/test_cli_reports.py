"""The command line: confirming a deletion, /reports and /report, with a fake Assistant."""

import signal
import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from assistant import cli
from assistant.models import PendingDeletion, Report, ReportInfo, TurnResult
from tests.test_cli import Fake, ok, run  # noqa: F401  (`run` is a fixture)

WHEN = datetime(2026, 3, 5, 9, 30)


def asks(*numbers, request_id=41):
    reports = [ReportInfo(report_id=n, title=f"Returns for Amélie {n}", created_at=WHEN) for n in numbers]
    pending = PendingDeletion(request_id=request_id, reports=reports)
    return TurnResult(status="awaiting_confirmation", pending_deletion=pending)


def done(text="Deleted."):
    return TurnResult(status="ok", message=text)


class Reports(Fake):
    def __init__(self, settings, *results, reports=()):
        super().__init__(settings, *results)
        self.reports, self.confirmed, self.opened = list(reports), [], []

    async def confirm(self, session, request_id, answer, on_progress):
        self.confirmed.append((request_id, answer))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def stop(self, session):
        self.stops += 1
        return True

    def list_reports(self, session):
        return self.reports

    def open_report(self, session, report_id):
        self.opened.append(report_id)
        return next((r for r in self.reports if r.report_id == report_id), None)


@pytest.mark.parametrize("answer", ["yes", "no", "", "only the first one", "1"])
def test_the_answer_goes_to_confirm_as_typed(run, settings, answer):
    _, out, fake = run("delete", answer, "next", fake=Reports(settings, asks(3, 8), done(), ok()))
    assert fake.confirmed == [(41, answer)] and fake.sent == ["delete", "next"] and fake.stops == 0
    for part in ("Reports to delete: 2", "3. Returns for Amélie 3 (5 Mar 2026)", "8. Returns", "permanent",
                 "Type yes"):
        assert part in out


def test_a_new_list_is_confirmed_too_and_a_long_one_needs_the_number(run, settings):
    fake = Reports(settings, asks(*range(1, 13)), asks(2, request_id=42), done())
    _, out, fake = run("delete", "just the second", "yes", fake=fake)
    assert fake.confirmed == [(41, "just the second"), (42, "yes")]
    assert "Type the number of reports (12)" in out and all(f"Amélie {n} " in out for n in range(1, 13))


@pytest.mark.parametrize("key", [KeyboardInterrupt(), EOFError()])
def test_ctrl_c_and_end_of_input_cancel(run, settings, key):
    before = signal.getsignal(signal.SIGINT)
    _, out, fake = run("delete", key, "yes", fake=Reports(settings, asks(3), ok()))
    assert fake.stops == 1 and fake.confirmed == [] and fake.sent == ["delete", "yes"]
    assert "Nothing was deleted." in out and signal.getsignal(signal.SIGINT) is before


def test_a_command_cancels_then_runs(run, settings):
    _, out, fake = run("delete", "/reports", "yes", fake=Reports(settings, asks(3), ok()))
    assert fake.stops == 1 and fake.confirmed == [] and fake.sent == ["delete", "yes"]
    assert out.index("Nothing was deleted.") < out.index("no saved reports yet")


def test_a_failed_confirm_leaves_nothing_waiting(run, settings):
    fake = Reports(settings, asks(3), RuntimeError("secret"), ok())
    _, out, fake = run("delete", "yes", "again", fake=fake)
    assert fake.stops == 1 and fake.sent == ["delete", "again"]
    assert "Something went wrong" in out and "secret" not in out


def test_list_and_open(run, settings):
    reports = [
        Report(report_id=3, title="[red]Søren\x1b[2J", created_at=WHEN, chat_id=1,
               text="[bold]Zoë[/bold] \x1b[31mred"),
        Report(report_id=4, title="Q3", created_at=WHEN, chat_id=1, incomplete=True, text="Body."),
    ]
    _, out, fake = run("/reports", "/report 3", "/report 4", fake=Reports(settings, reports=reports))
    assert "\x1b" not in out and fake.sent == [] and fake.opened == [3, 4]
    for part in ("3. [red]Søren", "4. Q3 (5 Mar 2026, not complete)", "[bold]Zoë[/bold]", "Body.",
                 "Report 4, made on 5 Mar 2026", "This report is not complete."):
        assert part in out


def test_bad_report_numbers(run, settings):
    lines = ("/report", "/report x", "/report -1", "/report 1 2", "/report " + "9" * 30, "/report 99")
    _, out, fake = run(*lines, fake=Reports(settings))
    assert fake.opened == [99] and fake.sent == []
    assert out.count("Please type /report") == 5 and "no report with that number" in out


def test_typed_ahead_is_discarded_on_windows(monkeypatch):
    typed = list("yes\r")
    monkeypatch.setattr(cli, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    keyboard = SimpleNamespace(kbhit=lambda: bool(typed), getwch=lambda: typed.pop(0))
    monkeypatch.setitem(sys.modules, "msvcrt", keyboard)
    cli._discard_typed_ahead()
    assert typed == []
