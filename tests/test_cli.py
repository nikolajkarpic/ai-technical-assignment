"""The command line with a fake Assistant: what is shown, the commands, Ctrl+C and Ctrl+D."""

import asyncio
import logging
import signal
import sqlite3

import pytest

from assistant import cli
from assistant.config import load_scope
from assistant.models import Reply, TurnResult
from assistant.service import Setup
from assistant.storage.store import Store
from assistant.tracing.trace import TurnRecorder, write_record


class Fake:
    def __init__(self, settings, *results):
        self.settings, self.results = settings, list(results)
        self.sent, self.started, self.stops, self.setup = [], [], 0, Setup()
        self.stopped = None

    async def check_setup(self):
        return self.setup

    def executives(self):
        return [load_scope(name, self.settings) for name in ("ceo", "calvin_klein_manager", "diesel_manager")]

    def start(self, user_id):
        self.started.append(user_id)
        return type("Session", (), {"scope": load_scope(user_id, self.settings)})()

    async def send(self, session, text, on_progress):
        self.sent.append(text)
        on_progress("Looking at sales")
        result = self.results.pop(0)
        if result == "wait for Ctrl+C":
            self.stopped = asyncio.Event()
            signal.raise_signal(signal.SIGINT)
            signal.raise_signal(signal.SIGINT)
            await asyncio.wait_for(self.stopped.wait(), 5)
            return TurnResult(status="stopped", message="Stopped. You can ask your next question.", code="AAAAAA")
        return result

    def stop(self, session):
        self.stops += 1
        self.stopped.set()
        return True

    def close(self):
        pass


@pytest.fixture
def run(monkeypatch, capsys, settings):
    """Run the program with these input lines; an exception among them is raised by input()."""
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level

    def go(*lines, argv=("--user", "ceo"), fake=None, exit_now=None):
        fake = fake or Fake(settings)
        script = list(lines)

        def read(prompt=""):
            print(prompt, end="")
            item = script.pop(0) if script else EOFError()
            if isinstance(item, BaseException):
                raise item
            return item

        monkeypatch.setattr("builtins.input", read)
        monkeypatch.setattr(cli, "_build_assistant", lambda settings: fake)
        code = cli.main(list(argv), exit_now=exit_now)
        out, err = capsys.readouterr()
        assert err == ""
        assert max(map(len, out.splitlines()), default=0) <= 80
        return code, out, fake

    yield go
    logging.captureWarnings(False)
    root.handlers[:], root.level = handlers, level


def ok(kind="answer", text="Fine.", **fields):
    return TurnResult(status="ok", reply=Reply(kind=kind, text=text, **fields), code="K7M2QX")


def test_answer_and_report(run, settings):
    table = "| Brand | Revenue |\n|---|---|\n| Diesel | 1,200 |"
    report = ok("report", "## Summary\nAll good.", title="Returns in Q3", missing="September")
    report.saved_report_id = 7
    code, out, fake = run("a", "b", fake=Fake(settings, ok(text=table), report))
    assert code == 0 and fake.sent == ["a", "b"]
    for part in ("Diesel", "1,200", "Returns in Q3", "All good.", "Not complete: September", "Saved as report 7",
                 "ref K7M2QX", "... Looking at sales", "Goodbye."):
        assert part in out
    assert "|---|" not in out


@pytest.mark.parametrize("kind", ["answer", "report", "question", "declined"])
def test_model_text_is_shown_literally(run, settings, kind):
    text = (
        "[bold]x[/bold] \x1b[31mred\x1b[0m \x1b]8;;http://evil\x07y\x07 <b>tag</b> &#x202e; "
        "[site](http://example.com)\n\n[NAME_1]: 500"
    )
    result = ok(kind, text, title="[red]T\x1b[2J" if kind == "report" else None)
    _, out, _ = run("a", fake=Fake(settings, result))
    assert "\x1b" not in out and "\x07" not in out and "\u202e" not in out
    for part in ("[bold]x[/bold]", "[NAME_1]: 500", "<b>tag</b>", "&#x202e;", "http://example.com"):
        assert part in out
    if kind == "report":
        assert "[red]T" in out


def test_number_picks_the_choice_only_right_after_the_question(run, settings):
    question = ok("question", "Best by what?", choices=["By revenue", "By orders"])
    _, out, fake = run("who?", "/help", "2", "1", fake=Fake(settings, question, ok(), ok()))
    assert "1. By revenue" in out
    assert fake.sent == ["who?", "By orders", "1"]


def test_paste_that_arrives_line_by_line_is_one_message(run, monkeypatch, settings):
    waiting = [True, True, False]
    monkeypatch.setattr(cli, "_more_is_waiting", lambda: waiting.pop(0) if waiting else False)
    _, out, fake = run("Who are our", "best customers", "in May?", "Thanks", fake=Fake(settings, ok(), ok()))
    assert fake.sent == ["Who are our\nbest customers\nin May?", "Thanks"]
    assert out.count("sent as one message") == 1


def test_failed_shows_the_code_once(run, settings):
    failed = TurnResult(status="failed", message="Not available. (Code: K7M2QX)", code="K7M2QX")
    _, out, _ = run("a", fake=Fake(settings, failed))
    assert out.count("K7M2QX") == 1


def test_commands(run):
    code, out, fake = run("/help", "/nonsense now", "", "/switch", "9", "3", "/quit", "never sent")
    assert code == 0 and fake.sent == []
    assert fake.started == ["ceo", "diesel_manager"]
    assert "Unknown command" in out and "from 1 to 3" in out and "Started a new chat" in out
    assert "You are: Diesel manager (Diesel)" in out
    assert "/reports" in out and "/report <number>" in out and "/chats" in out


def test_choose_at_start(run):
    code, out, fake = run("2", "/exit", argv=())
    assert code == 0 and fake.started == ["calvin_klein_manager"]
    assert "CEO (all brands)" in out


def test_unknown_user(run):
    code, out, fake = run(argv=("--user", "nobody"))
    assert code == 2 and "ceo, calvin_klein_manager, diesel_manager" in out and fake.started == []


def test_setup_problems(run, settings):
    fake = Fake(settings)
    fake.setup = Setup(problems=["No project is set.", "No key."])
    code, out, _ = run(fake=fake)
    assert "specs/001-cli-assistant/quickstart.md" in out and "README" not in out
    assert code == 1 and "1. No project is set." in out and "2. No key." in out and fake.started == []


def test_the_chat_starts_with_a_warning(run, settings):
    fake = Fake(settings, ok())
    fake.setup = Setup(warnings=["BigQuery is down."])
    code, out, _ = run("a", fake=fake)
    assert code == 0 and "Please note: BigQuery is down." in out and fake.sent == ["a"]


@pytest.mark.parametrize("error", [sqlite3.OperationalError("secret path"), OSError("secret path")])
def test_storage_error(run, settings, error):
    fake = Fake(settings)

    def start(user_id):
        raise error

    fake.start = start
    code, out, _ = run(fake=fake)
    assert code == 1 and "writable" in out and "secret" not in out


def test_gaps(run, settings):
    assert "No questions" in run(argv=("gaps",))[1]
    Store(settings.database_path).add_gap("How old are\x1b[2J our customers?", "words", "top-customers", 0.7)
    assert "How old are our customers? (closest: top-customers, 0.70) [searched by words" in " ".join(run(argv=("gaps",))[1].split())


def test_broken_settings(run, monkeypatch):
    def broken():
        cli.Settings(_env_file=None, max_queries="sk-secret")

    monkeypatch.setattr(cli, "load_settings", broken)
    code, out, _ = run()
    assert code == 1 and "MAX_QUERIES" in out and "sk-secret" not in out


def test_ctrl_c_stops_the_turn_and_the_chat_goes_on(run, settings):
    before = signal.getsignal(signal.SIGINT)
    code, out, fake = run("big", "next", fake=Fake(settings, "wait for Ctrl+C", ok(text="Second.")))
    assert code == 0 and fake.stops == 2
    assert "Stopped." in out and "Second." in out
    assert signal.getsignal(signal.SIGINT) is before


@pytest.mark.parametrize("key", [KeyboardInterrupt(), EOFError()])
@pytest.mark.parametrize("argv", [(), ("--user", "ceo")])
def test_closing_at_a_prompt(run, key, argv):
    code, out, _ = run(key, argv=argv)
    assert code == 0 and out.rstrip().endswith("Goodbye.")


@pytest.mark.parametrize(
    "way", ["/quit", "end of input", "Ctrl+C", "setup problems", "setup fails", "storage", "error"]
)
def test_the_last_traces_are_sent_before_the_program_ends(run, settings, way):
    fake, order = Fake(settings), []
    fake.close = lambda: order.append("close")
    lines = {"/quit": ["/quit"], "Ctrl+C": [KeyboardInterrupt()]}.get(way, [])
    if way == "setup problems":
        fake.setup = Setup(problems=["No key."])

    def fail(*args):
        raise sqlite3.OperationalError() if way == "storage" else RuntimeError()

    if way in ("storage", "error"):
        fake.start = fail
    if way == "setup fails":
        fake.check_setup = fail
    run(*lines, fake=fake, exit_now=order.append)
    assert order == ["close", 0 if way in ("/quit", "end of input", "Ctrl+C") else 1]


def test_ctrl_c_while_the_last_traces_are_sent(run, settings):
    fake, codes = Fake(settings), []

    def close():
        raise KeyboardInterrupt

    fake.close = close
    run("/quit", fake=fake, exit_now=codes.append)
    assert codes == [0]


def test_nothing_logged_to_the_screen(run, settings):
    fake = Fake(settings, ok())

    async def check_setup():
        logging.info("Initializing BigQuery client")
        logging.error("client error")
        logging.getLogger("httpx").info("request")
        import warnings

        warnings.warn("storage module missing")
        return Setup()

    fake.check_setup = check_setup
    _, out, _ = run("a", fake=fake)  # `run` also asserts that stderr is empty
    assert "client error" not in out and "Initializing" not in out
    log = (settings.trace_path.parent / "assistant.log").read_text("utf-8")
    assert "client error" in log and "storage module missing" in log and "Initializing" not in log


def test_trace_and_stats(run, settings):
    recorder = TurnRecorder(chat_id=1, user_id="ceo", message="hello there", mask=lambda text: text)
    write_record(settings.trace_path, recorder.finish("ok", reply="Hi."))
    code, out, _ = run(argv=("trace", recorder.code.lower()))
    assert code == 0 and "hello there" in out
    code, out, _ = run(argv=("trace", "ZZZZZZ"))
    assert code == 1 and "No turn with the code ZZZZZZ" in out
    code, out, _ = run(argv=("stats",))
    assert code == 0 and "turns: 1" in out


def test_trace_and_stats_show_ratings(run, settings, monkeypatch):
    recorder = TurnRecorder(chat_id=1, user_id="ceo", message="hello", mask=lambda text: text)
    write_record(settings.trace_path, recorder.finish("ok", reply="Hi."))
    assert "rating" not in run(argv=("trace", recorder.code))[1] + run(argv=("stats",))[1]
    assert not settings.database_path.exists()  # looking must not create it

    monkeypatch.setattr(Store, "get_rating", lambda self, answer_id: ("bad", "wrong [red]\x1b[2J period"))
    monkeypatch.setattr(Store, "count_ratings", lambda self: {"good": 2, "bad": 1})
    Store(settings.database_path)
    out = run(argv=("trace", recorder.code))[1]
    assert "rating: bad" in out and "wrong [red] period" in out
    assert "ratings: good 2, bad 1" in run(argv=("stats",))[1]

    settings.database_path.write_bytes(b"not a database" * 100)
    for argv, shown in ((("trace", recorder.code), "hello"), (("stats",), "turns: 1")):
        code, out, _ = run(argv=argv)
        assert code == 0 and shown in out and "rating" not in out


def test_the_offer_is_shown_once_below_the_answer(run, settings):
    result = ok(text="Sales rose.")
    result.offer = "You often ask for tables. Should I always use them? Just say yes."
    _, out, _ = run("a", fake=Fake(settings, result))
    assert out.count("You often ask for tables.") == 1
    assert out.index("Sales rose.") < out.index("You often ask") < out.index("ref K7M2QX")
