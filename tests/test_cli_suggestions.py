"""The developer command `python -m assistant suggestions`."""

import tomllib

import pytest

from assistant.api import create_app
from assistant.golden import suggestions as decide
from tests.conftest import WEB_SECRET
from tests.test_cli import run  # noqa: F401  (fixture)
from tests.test_suggestions import SQL, TRIOS, bucket_file, suggest  # noqa: F401  (fixtures)

REFUSED = b"""
[[trio]]
id = "forgotten"
question = "How much did Diesel sell?"
sql = "SELECT 1"
report = "Say it."
definitions = []
status = "approved"
author = "me"
version = 1
checked_on = 2026-12-24
"""


def words(text):
    return " ".join(text.split())


def test_the_list(run, suggest, bucket_file):  # noqa: F811
    store, add = suggest
    add(question="Diesel [red]sales\x1b[2J for customer 12?", queries=[f"{SQL}\nWHERE user_id = 12"])
    add(question="diesel [red]sales\x1b[2J for customer 12", queries=[f"{SQL}\nWHERE user_id = 12"])
    add("bad", "And in June?")
    store.close_suggestion(2, "rejected")
    add("bad", "And in June?")
    bucket_file.write_bytes(TRIOS + b"\n" + REFUSED)

    code, out, _ = run(argv=("suggestions",))
    text = words(out)
    assert code == 0 and "\x1b" not in out
    assert "1. example, rated 2 times Question: Diesel [red]sales for customer 12? Codes: CODE1, CODE2" in text
    assert text.count("Comment: Secretcomment") == 3
    assert "Make general: Diesel; customer 12; user_id = 12" in text and "WHERE user_id = 12" in out
    assert "3. test question, rated once, decided before Question: And in June? Codes: CODE4" in text
    assert "2. test" not in text
    assert '"forgotten" is not used, because it names a brand: Diesel' in text


def test_nothing_to_decide(run, bucket_file):  # noqa: F811
    code, out, _ = run(argv=("suggestions",))
    assert code == 0 and out.strip() == "No open suggestions."


def test_approve_and_reject(run, suggest, bucket_file):  # noqa: F811
    store, add = suggest
    add()
    add("bad")
    add("bad", "And in June?")
    code, out, _ = run(argv=("suggestions", "approve", "1"))
    assert code == 0 and "trios.toml" in out
    assert "set its status to approved, run the evaluation (python -m evals golden)" in words(out)
    code, out, _ = run(argv=("suggestions", "approve", "2"))
    assert code == 0 and "from_ratings.toml" in out.replace("\n", "") and "unfinished" in out  # a long path is wrapped
    before = bucket_file.read_bytes(), decide.CASES_FILE.read_bytes()
    code, out, _ = run(argv=("suggestions", "reject", "3"))
    assert code == 0 and "Suggestion 3 was rejected" in out
    assert (bucket_file.read_bytes(), decide.CASES_FILE.read_bytes()) == before
    assert "No open suggestions" in run(argv=("suggestions",))[1]


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_an_unknown_or_closed_number(run, suggest, bucket_file, action):  # noqa: F811
    store, add = suggest
    add()
    store.close_suggestion(1, "rejected")
    for number, reason in (("1", "already rejected"), ("7", "There is no suggestion 7")):
        code, out, _ = run(argv=("suggestions", action, number))
        assert code == 1 and reason in out
    assert bucket_file.read_bytes() == TRIOS


def test_a_broken_file(run, suggest, bucket_file):  # noqa: F811
    store, add = suggest
    add()
    bucket_file.write_bytes(b"[[trio]\n")
    code, out, _ = run(argv=("suggestions", "approve", "1"))
    assert code == 1 and "not valid TOML" in words(out) and store.get_suggestion(1).status == "open"


def test_in_docker_an_approval_would_be_lost(run, suggest, bucket_file, settings):  # noqa: F811
    settings.google_login_file = "/home/me/login.json"
    store, add = suggest
    add()
    code, out, _ = run(argv=("suggestions", "approve", "1"))
    assert code == 1 and "Nothing was changed" in words(out)
    assert store.get_suggestion(1).status == "open" and bucket_file.read_bytes() == TRIOS


def test_executives_cannot_reach_it(run, suggest, bucket_file, settings):  # noqa: F811
    settings.web_jwt_secret = WEB_SECRET
    store, add = suggest
    add(question="Hidden question?")
    lines = ("/suggestions", "/suggestions approve 1", "/approve 1", "/reject 1")
    _, out, fake = run(*lines, "/help", "/quit")
    assert out.count("Unknown command") == 4 and fake.sent == [] and "Hidden question" not in out
    assert "suggest" not in out.partition("Type your question")[2]
    paths = str(create_app(settings).openapi()["paths"]).lower()
    assert "/rating" in paths and not any(word in paths for word in ("suggestion", "approve", "reject"))
    assert store.get_suggestion(1).status == "open" and tomllib.loads(bucket_file.read_text("utf-8"))["trio"][0]["id"] == "mine"
