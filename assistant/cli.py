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
import textwrap
import time
from collections.abc import Callable
from datetime import datetime

from markdown_it import MarkdownIt
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from assistant.config import Settings, list_executives, load_settings
from assistant.models import ChatInfo, PendingDeletion, ReportInfo, Scope, ToneVersion, ToneView, TurnResult
from assistant.storage.store import Store
from assistant.tone import PreviewUnavailable, ToneRefused
from assistant.tracing.report import clean_text, compute_stats, stats_view, trace_view
from assistant.tracing.trace import find_record, read_records

logger = logging.getLogger(__name__)

PROMPT = "> "
GOODBYE = "Goodbye."
WRONG_TEXT = "Something went wrong on our side. Please try again."
CANCELLED_TEXT = "The deletion was cancelled. Nothing was deleted."
NOTHING_TO_RATE_TEXT = "There is no answer to rate."
STORAGE_TEXT = (
    "The chat could not be opened, because its files cannot be read or written. Check that the data "
    "folder of the project (DATABASE_PATH) is writable."
)
TONE_FAILED_TEXT = "Something went wrong on our side, and the earlier tone stays. Please try again."
# The command, what it does, and whether it is only for someone who can change the company-wide tone.
TONE_COMMANDS = (
    ("/tone", "show both tones and which one applies", False),
    ("/tone set <text>", "set your own tone", False),
    ("/tone preview <text>", "see a tone on an example, saves nothing", False),
    ("/tone remove", "remove your own tone", False),
    ("/tone company set <text>", "set the tone for all without a personal one", True),
    ("/tone company history", "list the company-wide tones so far", True),
    ("/tone company restore <number>", "make an earlier one live again, 0: built-in", True),
)
HELP_TEXT = """Type your question in plain words and press Enter.

  /help             show this help
  /reports          list your saved reports
  /report <number>  read one saved report
  /good [comment]   say that the last answer was good
  /bad [comment]    say that the last answer was bad
  /tone             show the tone of the replies
  /chats            list your earlier chats
  /open <number>    go on with an earlier chat
  /switch           choose another executive (starts a new chat)
  /quit             close (also /exit or Ctrl+D)

Ctrl+C stops the question that is running, or cancels a waiting deletion.
Otherwise it closes."""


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


def _date(moment: datetime) -> str:
    return f"{moment.day} {moment:%b %Y}"


def _show_report(console: Console, title: str, text: str) -> None:
    heading = Text(_line(title), "bold")
    console.print(Panel(_Markdown(text), title=heading, title_align="left", padding=(1, 2)))


def _show_deletion(console: Console, pending: PendingDeletion) -> None:
    count = len(pending.reports)
    console.print(Text(f"Reports to delete: {count}", "bold"))
    for report in pending.reports:
        console.print(Text(f"  {report.report_id}. {_line(report.title)} ({_date(report.created_at)})"))
    console.print()
    console.print("Deletion is permanent.", style="bold yellow")
    if pending.needs_number:
        console.print(f"Type the number of reports ({count}) to delete them. Anything else cancels.")
    else:
        console.print("Type yes to delete. Anything else cancels.")


def _list_reports(console: Console, reports: list[ReportInfo]) -> None:
    if not reports:
        console.print("You have no saved reports yet. Ask for a report and it will be kept here.")
        return
    for report in reports:
        note = ", not complete" if report.incomplete else ""
        console.print(Text(f"  {report.report_id}. {_line(report.title)} ({_date(report.created_at)}{note})"))
    console.print("Type /report and a number to read one.", style="dim")


def _number(words: list[str]) -> int | None:
    # The length limit keeps the number within what the database can hold.
    return int(words[0]) if len(words) == 1 and words[0].isdecimal() and len(words[0]) <= 12 else None


def _open_report(console: Console, assistant, session, words: list[str]) -> None:
    if (number := _number(words)) is None:
        console.print("Please type /report and a report number, for example: /report 3")
        return
    report = assistant.open_report(session, number)
    if report is None:
        console.print("You have no report with that number. Type /reports to see your reports.")
        return
    _show_report(console, report.title, report.text)
    console.print(Text(f"Report {report.report_id}, made on {_date(report.created_at)}", "dim"))
    if report.incomplete:
        console.print("This report is not complete.", style="bold yellow")


def _list_chats(console: Console, chats: list[ChatInfo]) -> None:
    if not chats:
        console.print("You have no earlier chats yet.")
        return
    for chat in chats:
        console.print(Text(f"  {chat.chat_id}. {_line(chat.title)} ({_date(chat.updated_at)})"))
    console.print("Type /open and a number to go on with one.", style="dim")


def _open_chat(console: Console, assistant, session, words: list[str]):
    """The session of the opened chat, or the current one if it could not be opened."""
    if (number := _number(words)) is None:
        console.print("Please type /open and a chat number, for example: /open 3")
        return session
    opened = assistant.open_chat(session, number)
    if opened is None:
        console.print("You have no chat with that number. Type /chats to see your chats.")
        return session
    session, messages = opened
    for message in messages:
        console.print()
        if message.role == "user":
            console.print(Text(f"{PROMPT}{_line(message.text)}", "dim"))
        else:
            console.print(_Markdown(message.text))
    if session.chat_id == number:
        console.print(f"\nYou are back in chat {number}. Ask your next question.\n", style="dim")
    else:
        console.print("\nYour brands have changed since this chat, so your next question starts a new one.\n", style="dim")
    return session


async def _rate(console: Console, assistant, session, answer_id: str | None, rating: str, comment: str) -> None:
    try:
        if answer_id is None or not await assistant.rate(session, answer_id, rating, comment):
            console.print(NOTHING_TO_RATE_TEXT)
            return
    except ValueError:
        console.print("Your comment is too long. It can have at most 1,000 characters.")
    except Exception as error:
        logger.error("Storing a rating failed: %s", type(error).__name__)
        console.print("Your rating could not be saved. Please try again.")
    else:
        console.print("Thank you for your rating.")
        if rating == "bad" and not comment:
            console.print("A comment helps, for example: /bad the period is wrong", style="dim")


def _show_tones(console: Console, view: ToneView) -> None:
    for name, tone, none in (
        ("Your personal tone", view.personal, "not set"),
        ("Company-wide tone", view.company, "the built-in tone"),
    ):
        console.print(Text(f"{name}:", "bold"))
        console.print(Text(f"  {clean_text(tone.text) if tone else none}"))
    used = "your personal tone" if view.personal else "the company-wide tone" if view.company else "the built-in tone"
    console.print(f"Your replies use {used}.")


def _show_tone_commands(console: Console, view: ToneView) -> None:
    console.print("\nCommands:")
    for usage, does, company_only in TONE_COMMANDS:
        if view.can_change_company or not company_only:
            console.print(Text(f"  {usage:<32}{does}"))


def _show_tone_versions(console: Console, versions: list[ToneVersion]) -> None:
    if not versions:
        console.print("The company-wide tone has not been changed yet. The built-in tone is live.")
        return
    for version in versions:
        note = f", restored from {version.restored_from}" if version.restored_from is not None else ""
        live = ", live now" if version.live else ""
        line = f"  {version.version}. {_date(version.created_at)}, by {_line(version.user_id)}{note}{live}"
        console.print(Text(line, "bold" if version.live else ""))
        text = "built-in tone" if version.text is None else clean_text(version.text)
        console.print(Text(textwrap.indent(text, "     ")))
    console.print("Type /tone company restore and a number to make one live again, 0 for the built-in tone.", style="dim")


def _company_tone_changed(console: Console, view: ToneView) -> None:
    console.print("This is now live for everyone without a personal tone.")
    if view.personal:
        console.print("You have a personal tone, so you will not see this change in your own replies.")


def _next_word(text: str) -> tuple[str, str]:
    """The first word in small letters, and the rest as typed."""
    word, rest = (text.split(maxsplit=1) + ["", ""])[:2]
    return word.lower(), rest


async def _tone(console: Console, assistant, session, arguments: str) -> None:
    word, rest = _next_word(arguments)
    if company := word == "company":
        word, rest = _next_word(rest)
    try:
        match company, word, bool(rest):
            case False, "", False:
                view = assistant.tones(session)
                _show_tones(console, view)
                _show_tone_commands(console, view)
            case False, "set", True:
                await assistant.set_personal_tone(session, rest)
                console.print("Saved. It applies from your next message, in all of your chats.")
            case False, "preview", True:
                console.print("Preparing the example...", style="dim")
                preview = await assistant.preview_tone(session, rest)
                console.print("This is an example with made-up figures.")
                for name, text in (("Current tone", preview.current), ("New tone", preview.new)):
                    console.print(Text(f"\n{name}:", "bold"))
                    console.print(_Markdown(text))
                console.print("\nNothing was saved.")
            case False, "remove", False:
                view = await assistant.set_personal_tone(session, None)
                used = "company-wide" if view.company else "built-in"
                console.print(f"You have no personal tone. The {used} tone applies again.")
            case True, "set", True:
                _company_tone_changed(console, await assistant.set_company_tone(session, rest))
            case True, "history", False:
                _show_tone_versions(console, assistant.company_tone_versions(session))
            case True, "restore", True if (number := _number(rest.split())) is not None:
                if number == 0:
                    view = await assistant.set_company_tone(session, None)
                else:
                    view = await assistant.restore_company_tone(session, number)
                if view is None:
                    console.print("There is no version with that number. Type /tone company history to see them.")
                else:
                    _company_tone_changed(console, view)
            case _:
                view = assistant.tones(session)
                if company and not view.can_change_company:
                    raise PermissionError
                _show_tone_commands(console, view)
    except PermissionError:
        console.print("Only the CEO can change the company-wide tone.")
    except (ToneRefused, PreviewUnavailable) as error:
        console.print(Text(str(error)))
    except Exception as error:
        logger.error("A tone command failed: %s", type(error).__name__)
        console.print(TONE_FAILED_TEXT)


def _show(console: Console, result: TurnResult) -> None:
    console.print()
    reply = result.reply
    if reply is not None:
        if reply.kind == "report":
            _show_report(console, reply.title, reply.text)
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
        _show_deletion(console, result.pending_deletion)
    if result.saved_report_id is not None:
        console.print(Text(f"Saved as report {result.saved_report_id}", "green"))
    if result.offer:
        console.print()
        console.print(Text(clean_text(result.offer)))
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


async def _turn(console: Console, assistant, session, call, *args) -> TurnResult:
    """Run `send` or `confirm`. Ctrl+C meanwhile stops the turn; pressing it again changes nothing."""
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
            return await call(session, *args, progress)
        with console.status(waiting):
            return await call(session, *args, progress)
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


def _read(console: Console) -> str:
    """One message: a line, or all the lines of a paste."""
    lines = [_ask(console)]
    while _more_is_waiting():  # a paste. An unfinished last line waits for Enter
        lines.append(_ask(console, ""))
    return "\n".join(lines).strip()


def _discard_typed_ahead() -> None:
    """What was typed before the list appeared must not answer it."""
    if not sys.stdin.isatty():
        return
    if os.name == "posix":
        import termios

        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    elif os.name == "nt":
        import msvcrt

        while msvcrt.kbhit():
            msvcrt.getwch()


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


async def _chat(console: Console, assistant, setup, executives: list[Scope], user_id: str | None) -> int:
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
    pending: PendingDeletion | None = None  # a deletion waiting for the user's answer
    answer_id: str | None = None  # of the reply just shown, if it can be rated
    while True:
        try:
            text = _read(console)
        except (EOFError, KeyboardInterrupt):
            if pending is None:
                raise
            assistant.stop(session)
            pending = None
            console.print()
            console.print(CANCELLED_TEXT)
            continue
        if not text and pending is None:  # just Enter also answers a deletion list, with no
            continue
        if text.startswith("/"):
            command, *words = text.split()
            command = command.lower()
            if pending is not None:
                assistant.stop(session)
                pending = None
                console.print(CANCELLED_TEXT)
            if command in ("/quit", "/exit"):
                console.print(GOODBYE)
                return 0
            if command in ("/good", "/bad"):
                comment = text[len(command) :].strip()  # as typed
                await _rate(console, assistant, session, answer_id, command[1:], comment)
            elif command == "/tone":
                await _tone(console, assistant, session, text[len(command) :])
            elif command == "/help":
                console.print(Text(HELP_TEXT))
            elif command in ("/reports", "/report"):
                try:
                    if command == "/reports":
                        _list_reports(console, assistant.list_reports(session))
                    else:
                        _open_report(console, assistant, session, words)
                except Exception as error:
                    logger.error("Showing reports failed: %s", type(error).__name__)
                    console.print(WRONG_TEXT)
            elif command in ("/chats", "/open"):
                try:
                    if command == "/chats":
                        _list_chats(console, assistant.list_chats(session))
                    elif (opened := _open_chat(console, assistant, session, words)) is not session:
                        session, choices, answer_id = opened, [], None
                except Exception as error:
                    if command == "/open":
                        answer_id = None  # part of the other chat may be on the screen
                    logger.error("Showing chats failed: %s", type(error).__name__)
                    console.print(WRONG_TEXT)
            elif command == "/switch":
                scope = _choose(console, assistant.executives())
                if scope is None:
                    console.print(GOODBYE)
                    return 0
                session, choices, answer_id = assistant.start(scope.user_id), [], None
                console.print("\nStarted a new chat.")
                _intro(console, session.scope)
            else:
                console.print("Unknown command. Type /help to see what you can do. Nothing was sent.")
            continue
        if pending is not None:
            call, args = assistant.confirm, (pending.request_id, text)  # the assistant judges the answer
        elif text.isdecimal() and 1 <= int(text) <= len(choices):
            text = choices[int(text) - 1]
            console.print(Text(f"{PROMPT}{_line(text)}", "dim"))
        elif "\n" in text:
            console.print("Your pasted lines are sent as one message.", style="dim")
        if pending is None:
            call, args = assistant.send, (text,)
        choices, pending, answer_id = [], None, None
        try:
            result = await _turn(console, assistant, session, call, *args)
            _show(console, result)
        except Exception as error:
            logger.error("Showing a turn failed: %s", type(error).__name__)
            assistant.stop(session)  # a list that was not shown must not stay waiting
            console.print(WRONG_TEXT)
            continue
        answer_id = result.answer_id
        pending = result.pending_deletion
        if pending is not None:
            _discard_typed_ahead()
        if result.reply is not None and result.reply.kind == "question":
            choices = result.reply.choices


async def _run(
    console: Console,
    settings: Settings,
    executives: list[Scope],
    user_id: str | None,
    exit_now: Callable[[int], None] | None,
) -> int:
    """Run the chat and end it without a traceback, after sending the last traces.

    `exit_now` is os._exit when run as a program. asyncio and the interpreter both wait for worker
    threads, and after a stop a BigQuery thread may still run for minutes. Nothing is lost by not
    waiting: the database commits each write, and the trace and log files are closed or flushed as they
    are written. It must be called here, because asyncio.run does that waiting when we return.
    """
    assistant = None
    try:
        with console.status("Getting ready"):
            assistant = _build_assistant(settings)
            setup = await assistant.check_setup()
        code = await _chat(console, assistant, setup, executives, user_id)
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
    try:
        if assistant:
            assistant.close()  # takes at most 3 seconds
    finally:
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


def _from_database(settings: Settings, read: Callable):
    """What `read` gets from the database, or None: `trace` and `stats` also work without it."""
    if not settings.database_path.exists():  # opening it would create it
        return None
    try:
        return read(Store(settings.database_path))
    except (sqlite3.Error, OSError) as error:
        logger.error("Reading ratings failed: %s", type(error).__name__)
        return None


def _show_suggestions(console: Console, store: Store, settings: Settings) -> None:
    from assistant.golden.bucket import Bucket
    from assistant.golden.suggestions import to_make_general

    found = store.list_suggestions()
    if not found:
        console.print("No open suggestions.")
    for suggestion in found:
        times = "once" if suggestion.count == 1 else f"{suggestion.count} times"
        before = ", decided before" if suggestion.decided_before else ""
        kind = "example" if suggestion.kind == "example" else "test question"
        console.print(Text(f"{suggestion.number}. {kind}, rated {times}{before}", "bold"))
        console.print(Text(f"   Question: {_line(suggestion.question)}"))
        console.print(Text(f"   Codes: {_line(', '.join(suggestion.codes))}"))
        for comment in suggestion.comments:
            console.print(Text(f"   Comment: {_line(comment)}"))
        if general := to_make_general(suggestion):
            console.print(Text(f"   Make general: {_line('; '.join(general))}"))
        for query in suggestion.queries:
            console.print(Text(f"   Query:\n{textwrap.indent(clean_text(query), '     ')}"))
        console.print()
    if found:
        console.print("Look up an answer: python -m assistant trace <code>", style="dim")
        console.print("Decide: python -m assistant suggestions approve <number>, or reject <number>", style="dim")
    if refused := Bucket(settings).refused:
        console.print("\nExamples that are not used:", style="bold")
        for reason in refused:
            console.print(Text(f"  {_line(reason)}"))
        console.print("Remove the brand, or list it in not_brands if it is a normal word there.", style="dim")


def _suggestions(console: Console, settings: Settings, action: str | None, number: int | None) -> int:
    from assistant.golden.suggestions import SuggestionError, approve, reject

    if action == "approve" and settings.google_login_file:  # only set in Docker
        console.print("This changes files of the project, and in Docker they would be lost. Nothing was changed.")
        return 1
    store = Store(settings.database_path)
    try:
        if action == "approve":
            console.print(Text(clean_text(approve(store, settings, number))))
        elif action == "reject":
            reject(store, number)
            console.print(f"Suggestion {number} was rejected.")
        else:
            _show_suggestions(console, store, settings)
    except SuggestionError as error:
        console.print(Text(clean_text(error)))
        return 1
    return 0


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m assistant", description="Ask questions about your sales data in plain words."
    )
    parser.add_argument("--user", help="start as this demo executive, for example: ceo")
    commands = parser.add_subparsers(dest="command", title="commands for developers")
    trace = commands.add_parser("trace", help="show the steps of one answer")
    trace.add_argument("code", help="the short code shown with the answer (ref or Code)")
    commands.add_parser("stats", help="show the main figures")
    commands.add_parser("gaps", help="show the questions without a similar analyst example")
    suggestions = commands.add_parser("suggestions", help="show what ratings suggest, and approve or reject it")
    actions = suggestions.add_subparsers(dest="action")
    for action, text in (("approve", "add it to the project files, for you to complete"), ("reject", "close it")):
        actions.add_parser(action, help=text).add_argument("number", type=int)
    langfuse = commands.add_parser("langfuse", help="start Langfuse, which shows traces and evaluation results")
    langfuse.add_argument("--stop", action="store_true", help="stop it; its data stays")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, exit_now: Callable[[int], None] | None = None) -> int:
    args = _parse(argv)
    console = Console(markup=False, highlight=False, emoji=False)
    try:
        if args.command == "langfuse":  # needs no settings
            from assistant import langfuse_setup

            return langfuse_setup.stop(console) if args.stop else langfuse_setup.start(console)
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
            ratings = _from_database(settings, lambda store: store.count_ratings())
            console.print(stats_view(compute_stats(read_records(settings.trace_path)), ratings))
            return 0
        if args.command == "gaps":
            gaps = Store(settings.database_path).list_gaps()
            if not gaps:
                console.print("No questions without an example yet.")
            for gap in gaps:
                closest = f" (closest: {gap.closest}, {gap.similarity:.2f})" if gap.closest else ""
                weak = " [searched by words only, so an example may exist]" if gap.method == "words" else ""
                console.print(Text(f"{gap.created_at:%Y-%m-%d}  {_line(gap.question)}{closest}{weak}"))
            return 0
        if args.command == "suggestions":
            return _suggestions(console, settings, args.action, getattr(args, "number", None))
        if args.command == "trace":
            record = find_record(settings.trace_path, args.code)
            if record is None:
                console.print(Text(f"No turn with the code {_line(args.code)} was found."))
                return 1
            console.print(trace_view(record, _from_database(settings, lambda store: store.get_rating(record.turn_id))))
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
        return asyncio.run(_run(console, settings, executives, args.user, exit_now))
    except KeyboardInterrupt:
        console.print(f"\n{GOODBYE}")
        return 0
    except Exception as error:
        logger.error("The program ended: %s", type(error).__name__)
        console.print(WRONG_TEXT)
        return 1
