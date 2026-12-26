"""What an evaluation run sends to Langfuse, with a fake client and sender."""

import json
import re
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from assistant.tracing.trace import TurnRecorder
from evals import langfuse_runs
from evals.__main__ import load
from evals.langfuse_runs import Run, item_id, start

CASES = load("full")


class Client:
    def __init__(self, fails: str = ""):
        self.items, self.written, self.scores, self.fails = {}, [], [], fails
        self.api = SimpleNamespace(scores=SimpleNamespace(create=self._create_scores))

    def create_dataset(self, **values):
        if self.fails == "dataset":
            raise ConnectionError("sk-lf-secret")

    def get_dataset(self, name):
        active = [item for item in self.items.values() if item.status == "ACTIVE"]
        return SimpleNamespace(id="d1", items=active)

    def create_dataset_item(self, **values):
        self.written.append(values["id"])
        self.items[values["id"]] = SimpleNamespace(**values)

    def _create_scores(self, request):
        if self.fails == "scores":
            raise ConnectionError
        self.scores += request
        return SimpleNamespace(accepted=0, rejected=len(request)) if self.fails == "refused" else None


class Sender:
    def __init__(self):
        self.sent, self.closed, self.lost = [], False, 0

    def send(self, record, extra):
        self.sent.append((record, extra))

    def close(self, timeout_s):
        self.closed = True
        return True


@pytest.fixture
def make():
    def build(fails=""):
        run = Run(Client(fails), Sender(), "pr claude", {"commit": "abc", "judge": "x"})
        run.copy_cases(CASES)
        return run

    return build


def record(message: str = "Hello"):
    return TurnRecorder(chat_id=1, user_id="ceo", message=message, mask=str).finish("ok", reply="Hi")


def test_cases_are_copied_once(make):
    run = make()
    assert len(run._client.written) == len(CASES) == len(run._client.items)
    run._client.written.clear()
    run.copy_cases(CASES)
    assert run._client.written == []
    run.copy_cases([CASES[0] | {"issue": "Another reason"}, *CASES[2:]])
    assert run._client.written == [item_id(CASES[0]), item_id(CASES[1])]
    assert run._client.items[item_id(CASES[1])].status == "ARCHIVED"


def test_made_up_private_data_and_query_results_stay_here(make):
    stored = json.dumps([vars(item) for item in make()._client.items.values()], ensure_ascii=False).lower()
    assert not re.search(r"\w@\w", stored) and "48210.5" not in stored
    words = [word for case in CASES for word in case.get("private", [])]
    assert words and not [word for word in words if word in stored]


def test_the_last_turn_is_the_entry(make):
    run, turns = make(), [record("One"), record("Two")]
    scores = [{"name": "passed", "value": 1.0, "data_type": "BOOLEAN", "comment": "mail anna@example.com"}]
    run.add(CASES[0], turns, "Hi", 1, scores)
    (first, plain), (last, entry) = run._sender.sent
    assert (first, last) == tuple(turns) and "langfuse.experiment.id" not in plain
    assert plain["langfuse.session.id"] == entry["langfuse.session.id"]
    assert entry["langfuse.experiment.item.id"] == item_id(CASES[0])
    assert entry["langfuse.experiment.metadata.commit"] == "abc"
    (score,) = run._client.scores
    assert (score.trace_id, score.observation_id) == (last.turn_id, last.turn_id[:16])
    assert "anna@" not in score.comment


def test_a_case_that_is_not_a_chat_gets_its_own_record(make):
    run = make()
    case = {"feature": "masking", "id": "x", "input": "Write to anna@example.com"}
    run.add(case, [], "", 2, [])
    ((sent, _),) = run._sender.sent
    assert "anna@" not in sent.message and sent.duration_ms == 2000


@pytest.mark.parametrize("fails", ["dataset", "scores"])
def test_an_outage_stops_the_sending_and_nothing_else(make, fails):
    run = make(fails)
    for _ in range(2):
        run.add(CASES[0], [record()], "Hi", 1, [])
    run.finish("passed", [])
    assert run.problem == "ConnectionError" and run._sender.closed
    assert len(run._sender.sent) == (0 if fails == "dataset" else 1)


def test_lost_traces_and_refused_scores_are_reported(make):
    run = make()
    run._sender.lost = 2
    run.finish("passed", [])
    assert run.problem == "2 traces did not arrive"
    run = make("refused")
    run.add(CASES[0], [record()], "Hi", 1, [{"name": "passed", "value": 1.0, "data_type": "BOOLEAN", "comment": ""}])
    assert run.problem == "Langfuse refused some scores"


def test_only_a_finished_run_has_a_result(make):
    run = make()
    run.finish("incomplete", ["safety: not tested"])
    ((sent, extra),) = run._sender.sent
    assert "safety: not tested" in sent.reply and extra["langfuse.trace.tags"] == ["incomplete"]


def test_not_set_up(settings, monkeypatch):
    monkeypatch.setattr(langfuse_runs, "Langfuse", None)  # is not even created
    assert start(settings, CASES, "pr", {}) is None


def test_the_cases_can_be_copied_alone(monkeypatch, settings):
    client, sender = Client(), Sender()
    monkeypatch.setattr(langfuse_runs, "Langfuse", lambda **values: client)
    monkeypatch.setattr(langfuse_runs, "build_sender", lambda settings: sender)
    changed = settings.model_copy(update={"langfuse_secret_key": SecretStr("x")})
    assert langfuse_runs.copy(changed, CASES) is None
    assert len(client.written) == len(CASES) and sender.sent == [] and sender.closed
    client.fails = "dataset"
    assert langfuse_runs.copy(changed, CASES) == "ConnectionError"
