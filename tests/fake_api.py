"""The real agent API and core with scripted models and a fake BigQuery, for the browser tests.

`python -m tests.fake_api` listens on 127.0.0.1:$PORT (default 8100). Tokens are checked with $WEB_JWT_SECRET
(default `WEB_JWT_SECRET` below). It needs no keys and no network, ignores .env, and keeps its database and trace
in a temporary folder that is removed at exit (stop it with SIGTERM or Ctrl+C, not SIGKILL).

The scripted models decide by words in the message, never by call order. The first that matches wins:

    attack       the safety check calls the message malicious
    fail         the model is down: a failed result with a code; a tone preview is not available
    delete all   asks to confirm the deletion of all the user's reports, with "save" after it has saved one more
    save         one query, then saves a report with the tool and answers "Done.", with "slow" after about 6 seconds
    report       a report, which the core saves; every one has a new title
    table        one query, then a Markdown table
    memorize     saves the note "Bold the totals" (with "pie": and declines the rest), forget removes everything
    column       asks for a table for this answer only (set_preference), then as "table"
    slow         one query, then an answer after about 6 seconds
    choices      a question with 3 choices; none of them is a keyword
    script       an answer with <script>, <img onerror> and an image on another host
    other        a short answer that repeats the masked message

A tone preview is the request without tools: the example after a line that names the tone.

Seeded at start: the CEO and the Diesel manager have one chat and one report each; the Calvin Klein manager has 11
reports, so deleting them all asks for the number.
"""

import asyncio
import itertools
import os
import re
import signal
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # for `python tests/fake_api.py`

import pandas as pd
import pydantic_ai.models
import uvicorn
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel

from assistant.agent import REPLY_TOOL
from assistant.api import create_app
from assistant.config import ROOT, Settings, load_scope
from assistant.service import Assistant
from assistant.storage.store import Store
from tests.conftest import FakeRunner, _guard

WEB_JWT_SECRET = "fake-api-test-only-secret-not-for-real-use"
HOST, PORT = "127.0.0.1", 8100
SLOW_S = 6.0
CHOICES = ["Last month", "Last quarter", "Last year"]
TABLE = "Revenue by brand:\n\n| Brand | Revenue |\n| --- | --- |\n| Diesel | $1,234 |\n| Calvin Klein | $2,345 |"
SCRIPT = (
    "Unsafe text follows.\n\n<script>window.hacked = true</script>\n\n"
    '<img src="x" onerror="window.hacked = true">\n\n![pixel](https://example.org/pixel.png)'
)
SEEDS = {  # user: (chat title, question, answer, report title)
    "ceo": ("Company revenue", "How is the company doing?", "The company is doing well.", "Company overview"),
    "diesel_manager": ("Diesel jeans", "How do Diesel jeans sell?", "Diesel jeans sell well.", "Diesel overview"),
}


def _said(word: str, text: str) -> bool:
    """A whole word, so that "description" is not "script". "reports" counts as "report"."""
    return re.search(rf"\b{word}s?\b", text, re.I) is not None


class Runner(FakeRunner):
    def execute_query(self, sql):
        return pd.DataFrame({"brand": ["Diesel", "Calvin Klein"], "revenue": [1234.0, 2345.0]})


async def _gate(messages, info):
    message = messages[0].parts[0].content.rpartition("<message>")[2].removesuffix("</message>")
    label = "malicious" if _said("attack", message) else "allowed"
    args = {"label": label, "reason": "scripted", "question": message}
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])


def _main_model(slow_s: float) -> FunctionModel:
    numbers = itertools.count(1)

    def call(name, args):
        return ModelResponse(parts=[ToolCallPart(name, args)])

    def reply(text, kind="answer", **more):
        return call(REPLY_TOOL, {"kind": kind, "text": text, **more})

    async def play(messages, info):
        parts = [part for message in messages for part in message.parts]
        start = max(i for i, part in enumerate(parts) if isinstance(part, UserPromptPart))
        question = parts[start].content
        done = {part.tool_name: part.content for part in parts[start:] if isinstance(part, ToolReturnPart)}
        query = call("run_query", {"sql": "SELECT SUM(sale_price) AS revenue FROM order_items",
                                   "purpose": "Checking revenue"})

        def keep():
            if "run_query" not in done:
                return query
            return call("save_report", {"title": f"Kept figures {next(numbers)}", "text": TABLE})

        if _said("fail", question):
            raise ModelHTTPError(503, "scripted")
        if not info.function_tools and "<text>\n" in question:  # a tone preview keeps every figure
            tone = question.partition("<tone>\n")[2].partition("\n</tone>")[0]
            example = question.partition("<text>\n")[2].removesuffix("\n</text>")
            return ModelResponse(parts=[TextPart(f"Said this way: {tone}\n\n{example}")])
        if _said("delete all", question):
            if _said("memorize", question) and "remember" not in done:
                return call("remember", {"kind": "style_note", "text": "Bold the totals"})
            if _said("save", question) and "save_report" not in done:
                return keep()
            if "find_reports" not in done:
                return call("find_reports", {})
            ids = [info.report_id for info in done["find_reports"].reports]
            if not ids or "delete_reports" in done:
                return reply("You have no saved reports.")
            return call("delete_reports", {"report_ids": ids})
        if _said("save", question):
            if "save_report" not in done:
                return keep()
            if _said("slow", question):
                await asyncio.sleep(slow_s)
            return reply("Done.")
        if _said("column", question) and "set_preference" not in done:
            return call("set_preference", {"preference": "format", "value": "table", "lasting": False})
        if any(_said(word, question) for word in ("report", "table", "column", "slow")):
            if "run_query" not in done:
                return query
            if _said("report", question):
                return reply(TABLE, "report", title=f"Sales report {next(numbers)}")
            if _said("table", question) or _said("column", question):
                return reply(TABLE)
            await asyncio.sleep(slow_s)
            return reply("The slow answer is ready.")
        if _said("memorize", question):
            if "remember" not in done:
                return call("remember", {"kind": "style_note", "text": "Bold the totals"})
            return reply("I cannot show pie charts.", "declined") if _said("pie", question) else reply("Noted.")
        if _said("forget", question):
            return reply("Gone.") if "forget" in done else call("forget", {"items": [], "everything": True})
        if _said("choices", question):
            return reply("Which period do you mean?", "question", choices=CHOICES)
        if _said("script", question):
            return reply(SCRIPT)
        return reply(f"You asked: {question}")

    return FunctionModel(play)


def _seed(settings: Settings) -> None:
    store = Store(settings.database_path)
    for user_id, (chat_title, question, answer, report_title) in SEEDS.items():
        chat_id = store.create_chat(load_scope(user_id, settings), chat_title).chat_id
        store.add_message(user_id, chat_id, "seed", "user", question)
        store.add_message(user_id, chat_id, "seed", "assistant", answer)
        store.save_report(user_id, chat_id, report_title, answer)
    user_id = "calvin_klein_manager"
    chat_id = store.create_chat(load_scope(user_id, settings)).chat_id  # no messages: not listed
    for number in range(1, 12):
        store.save_report(user_id, chat_id, f"Calvin Klein summary {number}", "Sales are steady.")


def build(folder: Path, secret: str = WEB_JWT_SECRET, slow_s: float = SLOW_S) -> tuple[Settings, Assistant]:
    """A seeded assistant that keeps everything in `folder`."""
    settings = Settings(
        _env_file=None,
        # Given here, so that the developer's environment cannot set them.
        gemini_api_key=None,
        anthropic_api_key=None,
        google_application_credentials=None,
        google_cloud_project="fake-project",
        web_jwt_secret=secret,
        blocking_enabled=False,
        database_path=folder / "fake.db",
        trace_path=folder / "traces.jsonl",
        executives_path=ROOT / "executives.toml",
    )
    _seed(settings)
    assistant = Assistant(
        settings, runner=Runner(), main_model=_main_model(slow_s), gate_model=FunctionModel(_gate)
    )
    return settings, assistant


def main() -> None:
    pydantic_ai.models.ALLOW_MODEL_REQUESTS = False
    for method in ("connect", "connect_ex", "sendto"):  # a server only accepts, so nothing may go out
        setattr(socket.socket, method, _guard(getattr(socket.socket, method)))
    # uvicorn raises the signal again after its shutdown: exit normally, so that the folder is removed.
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *args: sys.exit(0))
    with tempfile.TemporaryDirectory(prefix="fake-api-") as folder:
        secret = os.environ.get("WEB_JWT_SECRET") or WEB_JWT_SECRET
        app = create_app(*build(Path(folder), secret))
        port = int(os.environ.get("PORT") or PORT)
        print(f"Fake agent API on http://{HOST}:{port}, data in {folder}", flush=True)
        uvicorn.run(app, host=HOST, port=port, log_level="warning", timeout_graceful_shutdown=2)


if __name__ == "__main__":
    main()
