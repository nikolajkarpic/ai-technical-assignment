"""The command line. It only shows things: every message and every safety rule goes through `Assistant`.

Imports here are light, so that `--help`, `trace` and `stats` are fast. The assistant itself is imported
only when chatting.
"""

import argparse
import asyncio
import logging
import os
import signal
import sqlite3
import sys
import time
from collections.abc import Callable

from markdown_it import MarkdownIt
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from assistant.config import Settings, list_executives, load_settings
from assistant.models import Scope, TurnResult
from assistant.tracing.report import clean_text, compute_stats, stats_view, trace_view
from assistant.tracing.trace import find_record, read_records

logger = logging.getLogger(__name__)

PROMPT = "> "
GOODBYE = "Goodbye."
WRONG_TEXT = "Something went wrong on our side. Please try again."
STORAGE_TEXT = (
    "The chat could not be opened, because its files cannot be read or written. Check that the data "
    "folder of the project (DATABASE_PATH) is writable."
)
HELP_TEXT = """Type your question in plain words and press Enter.

  /help     show this help
  /switch   choose another executive (starts a new chat)
  /quit     close (also /exit or Ctrl+D)

Ctrl+C stops the question that is running. When nothing is running, it closes."""


class _Markdown(Markdown):
    """Markdown from the model. Nothing may vanish or be hidden: links show their address, and HTML,
    `[NAME_1]: ...` lines and character codes such as `&#8238;` stay as written."""

    def __init__(self, text: str):
        text = clean_text(text)
        super().__init__(text, hyperlinks=False)
        parser = MarkdownIt("commonmark", {"html": False}).enable(["strikethrough", "table"])
        self.parsed = parser.disable(["reference", "entity"]).parse(text)


def _line(text: str) -> str:
    """Untrusted text as one safe line."""
    return " ".join(clean_text(text).split())


# Showing a result


def _show(console: Console, result: TurnResult) -> None:
    console.print()
    reply = result.reply
    if reply is not None:
        if reply.kind == "report":
            title = Text(_line(reply.title), "bold")
            console.print(Panel(_Markdown(reply.text), title=title, title_align="left", padding=(1, 2)))
        elif reply.kind == "declined":
            console.print(Text(clean_text(reply.text)))
        else:
            console.print(_Markdown(reply.text))
        if reply.choices:
            console.print()
            for number, choice in enumerate(reply.choices, 1):
                console.print(Text(f"  {number}. {_line(choice)}"))
            console.print("Type a number, or answer in your own words.", style="dim")
        if reply.missing:
            console.print()
            console.print(Text(f"Not complete: {clean_text(reply.missing)}", "bold yellow"))
    elif result.message is not None:
        console.print(Text(clean_text(result.message), "red" if result.status == "failed" else ""))
    else:
        # Confirming a deletion is a later task. Until then nothing can be deleted from here.
        for report in result.pending_deletion.reports:
            console.print(Text(f"  {report.report_id}. {_line(report.title)}"))
        console.print("Deleting reports cannot be confirmed here yet. Nothing was deleted.")
    if result.saved_report_id is not None:
        console.print(Text(f"Saved as report {result.saved_report_id}", "green"))
    if result.code and result.status != "failed":  # a failed message already has the code
        console.print(Text(f"ref {result.code}", "dim"))
    console.print()


# Waiting for an answer


class _Waiting:
    """The spinner's text: what is happening, and for how long."""

    def __init__(self):
        self.text = "Working"
        self.started = time.monotonic()

    def __rich__(self) -> Text:
        return Text(f"{self.text} ({time.monotonic() - self.started:.0f} s)", "dim")


async def _turn(console: Console, assistant, session, text: str) -> TurnResult:
    """Send one message. Ctrl+C meanwhile stops the turn; pressing it again changes nothing."""
    loop = asyncio.get_running_loop()
    waiting = _Waiting()

    def progress(step: str) -> None:
        step = _line(step)
        if not console.is_terminal and step != waiting.text:
            console.print(Text(f"... {step}"))
        waiting.text = step

    def interrupt(*_) -> None:
        loop.call_soon_threadsafe(assistant.stop, session)

    # signal.signal and not loop.add_signal_handler: the latter does not exist on Windows.
    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        if not console.is_terminal:
            return await assistant.send(session, text, progress)
        with console.status(waiting):
            return await assistant.send(session, text, progress)
    finally:
        signal.signal(signal.SIGINT, previous)


# Input


def _ask(console: Console, prompt: str = PROMPT) -> str:
    """One line from the user. Raises EOFError (Ctrl+D) or KeyboardInterrupt (Ctrl+C).

    Read on the event loop on purpose: nothing else runs between turns, and no thread is left
    blocked on the keyboard when we close.
    """
    # While a turn is not running, asyncio's own handler would not interrupt input().
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        line = input(prompt)
    finally:
        signal.signal(signal.SIGINT, previous)
    if not sys.stdin.isatty():
        console.print(Text(clean_text(line)))  # piped input is not echoed by a terminal
    return line


def _more_is_waiting() -> bool:
    """Whether a line typed or pasted after the last one is there already."""
    if os.name != "posix" or not sys.stdin.isatty():
        return False
    import select

    return bool(select.select([sys.stdin], [], [], 0.05)[0])


def _enable_line_editing() -> None:
    """Arrow keys and history. The history stays in memory only: it may hold private data."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    try:
        # Importing it is all it takes. Where it supports bracketed paste (GNU readline), a paste arrives
        # as one message; elsewhere line by line, and `_chat` joins the lines.
        import readline  # noqa: F401
    except ImportError:
        pass


# The chat


def _brands(scope: Scope) -> str:
    return "all brands" if scope.all_brands else ", ".join(scope.brands)


def _examples(scope: Scope) -> list[str]:
    if scope.all_brands:
        return [
            "How much did we sell last month?",
            "Which brands grew the most this year?",
            "Create a report on returns in the last quarter",
        ]
    brand = scope.brands[0]
    return [
        f"What were our {brand} sales last month?",
        "What are my top 5 products this year?",
        "Create a report on returns in the last quarter",
    ]


def _intro(console: Console, scope: Scope) -> None:
    console.print()
    console.print("Retail Data Assistant", style="bold")
    console.print(Text(f"You are: {_line(scope.name)} ({_line(_brands(scope))})"))
    console.print("This is a demo without login: anyone can choose any executive.", style="dim")
    console.print("\nYou can ask, for example:")
    for example in _examples(scope):
        console.print(Text(f"  - {_line(example)}"))
    console.print("\nType /help for help.\n", style="dim")


def _choose(console: Console, executives: list[Scope]) -> Scope | None:
    """None: the user wants to close."""
    console.print("\nWho are you?")
    menu = Table.grid(padding=(0, 1))  # a long list of brands wraps under its own name
    for number, scope in enumerate(executives, 1):
        menu.add_row(f"  {number}.", Text(f"{_line(scope.name)} ({_line(_brands(scope))})"))
    console.print(menu)
    while True:
        answer = _ask(console, "Number: ").strip()
        if answer in ("/quit", "/exit"):
            return None
        for number, scope in enumerate(executives, 1):
            if answer in (str(number), scope.user_id):
                return scope
        console.print(Text(f"Please type a number from 1 to {len(executives)}."))


def _build_assistant(settings: Settings):
    from assistant.service import Assistant

    return Assistant(settings)


async def _chat(console: Console, settings: Settings, executives: list[Scope], user_id: str | None) -> int:
    with console.status("Getting ready"):
        assistant = _build_assistant(settings)
        setup = await assistant.check_setup()
    if setup.problems:
        console.print("The assistant cannot start yet:\n")
        for number, problem in enumerate(setup.problems, 1):
            console.print(Text(f"  {number}. {clean_text(problem)}"))
        console.print("\nHow to set it up: see specs/001-cli-assistant/quickstart.md.")
        return 1
    for warning in setup.warnings:
        console.print(Text(f"Please note: {clean_text(warning)}", "yellow"))

    _enable_line_editing()
    if user_id is None:
        scope = _choose(console, executives)
        if scope is None:
            console.print(GOODBYE)
            return 0
        user_id = scope.user_id
    session = assistant.start(user_id)
    _intro(console, session.scope)

    choices: list[str] = []  # of the question just asked
    while True:
        lines = [_ask(console)]
        while _more_is_waiting():  # a paste. An unfinished last line waits for Enter
            lines.append(_ask(console, ""))
        text = "\n".join(lines).strip()
        if not text:
            continue
        if text.startswith("/"):
            command = text.split()[0].lower()
            if command in ("/quit", "/exit"):
                console.print(GOODBYE)
                return 0
            if command == "/help":
                console.print(Text(HELP_TEXT))
            elif command == "/switch":
                scope = _choose(console, assistant.executives())
                if scope is None:
                    console.print(GOODBYE)
                    return 0
                session, choices = assistant.start(scope.user_id), []
                console.print("\nStarted a new chat.")
                _intro(console, session.scope)
            else:
                console.print("Unknown command. Type /help to see what you can do. Nothing was sent.")
            continue
        if text.isdecimal() and 1 <= int(text) <= len(choices):
            text = choices[int(text) - 1]
            console.print(Text(f"{PROMPT}{_line(text)}", "dim"))
        elif "\n" in text:
            console.print("Your pasted lines are sent as one message.", style="dim")
        choices = []
        try:
            result = await _turn(console, assistant, session, text)
            _show(console, result)
        except Exception as error:
            logger.error("Showing a turn failed: %s", type(error).__name__)
            console.print(WRONG_TEXT)
            continue
        if result.reply is not None and result.reply.kind == "question":
            choices = result.reply.choices


async def _close(console: Console, chat, exit_now: Callable[[int], None] | None) -> int:
    """Run the chat and end it without a traceback.

    `exit_now` is os._exit when run as a program. asyncio and the interpreter both wait for worker
    threads, and after a stop a BigQuery thread may still run for minutes. Nothing is lost by not
    waiting: the database commits each write, and the trace and log files are closed or flushed as they
    are written. It must be called here, because asyncio.run does that waiting when we return.
    """
    try:
        code = await chat
    except (EOFError, KeyboardInterrupt, asyncio.CancelledError):
        console.print(f"\n{GOODBYE}")
        code = 0
    except (sqlite3.Error, OSError) as error:
        logger.error("Storage failed: %s", type(error).__name__)
        console.print(STORAGE_TEXT)
        code = 1
    except Exception as error:
        logger.error("The chat ended: %s", type(error).__name__)
        console.print(WRONG_TEXT)
        code = 1
    if exit_now:
        sys.stdout.flush()
        sys.stderr.flush()
        exit_now(code)
    return code


# Start


def _quiet_logging(settings: Settings) -> None:
    """Nothing technical on the screen. The client's BigQuery runner logs on the root logger, which
    would otherwise get a handler to the screen."""
    try:
        path = settings.trace_path.parent / "assistant.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(path, encoding="utf-8")
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler], force=True)
    for name in ("google", "httpx"):
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.captureWarnings(True)  # Python warnings go to the file too
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m assistant", description="Ask questions about your sales data in plain words."
    )
    parser.add_argument("--user", help="start as this demo executive, for example: ceo")
    commands = parser.add_subparsers(dest="command", title="commands for developers")
    trace = commands.add_parser("trace", help="show the steps of one answer")
    trace.add_argument("code", help="the short code shown with the answer (ref or Code)")
    commands.add_parser("stats", help="show the main figures")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, exit_now: Callable[[int], None] | None = None) -> int:
    args = _parse(argv)
    console = Console(markup=False, highlight=False, emoji=False)
    try:
        try:
            settings = load_settings()
        except Exception as error:
            # Only the names of the settings: the values may be keys.
            details = error.errors() if hasattr(error, "errors") else []
            names = ", ".join(str(item["loc"][0]).upper() for item in details if item.get("loc"))
            console.print("The settings could not be read. Check the .env file and your environment.")
            if names:
                console.print(Text(f"Please check: {_line(names)}"))
            return 1
        _quiet_logging(settings)

        if args.command == "stats":
            console.print(stats_view(compute_stats(read_records(settings.trace_path))))
            return 0
        if args.command == "trace":
            record = find_record(settings.trace_path, args.code)
            if record is None:
                console.print(Text(f"No turn with the code {_line(args.code)} was found."))
                return 1
            console.print(trace_view(record))
            return 0

        executives = [scope for scope in list_executives(settings) if scope.has_access]
        if not executives:
            console.print("No demo executive with access was found. Please check the executives.toml file.")
            return 1
        names = [scope.user_id for scope in executives]
        if args.user is not None and args.user not in names:
            console.print(Text(f"There is no executive called {_line(args.user)!r}."))
            console.print(Text(f"Choose one of: {', '.join(names)}"))
            return 2
        chat = _chat(console, settings, executives, args.user)
        return asyncio.run(_close(console, chat, exit_now))
    except KeyboardInterrupt:
        console.print(f"\n{GOODBYE}")
        return 0
    except Exception as error:
        logger.error("The program ended: %s", type(error).__name__)
        console.print(WRONG_TEXT)
        return 1
