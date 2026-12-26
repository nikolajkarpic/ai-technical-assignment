"""Stores evaluation runs in Langfuse, so that two versions can be compared case by case.

The files in `cases/` stay the source of truth. Everything here is optional: without Langfuse, or if it stops
answering, the evaluation goes on and only prints that the run was not stored.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from langfuse import Langfuse
from langfuse.api import CreateScoreRequest

from assistant.config import Settings
from assistant.models import TurnRecord
from assistant.safety.masking import Masker
from assistant.tracing.export import REQUEST_S, Sender, build_sender, main_span_id

DATASET = "retail-evaluation"
_CLOSE_S = 20  # a run sends many traces, and nobody is waiting for an answer
_NOT_SENT = ("queries", "private", "feature", "sets")  # query results and private words stay here

logging.getLogger("langfuse").setLevel(logging.CRITICAL)  # `problem` says what went wrong


def item_id(case: dict) -> str:
    return f"{case['feature']}.{case['id']}"


def masked(value: Any) -> Any:
    """Some cases hold made-up private data on purpose."""
    if isinstance(value, str):
        return Masker().mask(value)
    if isinstance(value, dict):
        return {key: masked(item) for key, item in value.items()}
    return [masked(item) for item in value] if isinstance(value, (list, tuple)) else value


def _item(case: dict) -> dict:
    asked = {name: case[name] for name in ("user", "conversation", "turns", "input", "questions") if name in case}
    rest = {name: value for name, value in case.items() if name not in asked and name not in (*_NOT_SENT, "issue")}
    return {
        "id": item_id(case),
        "input": masked(asked),
        "expected_output": masked(rest),
        "metadata": {"feature": case["feature"], "sets": case.get("sets", []), "issue": masked(case["issue"])},
    }


class Run:
    """One run of a set. `problem` is set once Langfuse fails. From then on, nothing is sent."""

    def __init__(self, client: Langfuse, sender: Sender, name: str, details: dict[str, str]):
        self.problem: str | None = None
        self._client, self._sender, self._name = client, sender, name
        self._id = uuid.uuid4().hex
        self._details = {f"langfuse.experiment.metadata.{key}": value for key, value in details.items()}
        self._dataset_id = ""

    def _try(self, action, *args) -> None:
        if self.problem is None:
            try:
                action(*args)
            except Exception as error:
                self.problem = type(error).__name__

    def copy_cases(self, cases: list[dict]) -> None:
        """All cases of the repository. Only what changed is written, because each change makes a new version."""
        self._try(self._copy_cases, cases)

    def _copy_cases(self, cases: list[dict]) -> None:
        self._client.create_dataset(name=DATASET, description="Copied from evals/cases/. Change the cases there.")
        dataset = self._client.get_dataset(DATASET)
        self._dataset_id = dataset.id
        stored = {item.id: item for item in dataset.items}
        for item in map(_item, cases):
            old = stored.pop(item["id"], None)
            if old is None or any(getattr(old, name) != item[name] for name in ("input", "expected_output", "metadata")):
                self._client.create_dataset_item(dataset_name=DATASET, status="ACTIVE", **item)
        for old in stored.values():  # no longer in the repository
            self._client.create_dataset_item(
                dataset_name=DATASET, id=old.id, input=old.input, expected_output=old.expected_output,
                metadata=old.metadata, status="ARCHIVED",
            )

    def add(self, case: dict, records: list[TurnRecord], shown: str, seconds: float, scores: list[dict]) -> None:
        """One finished case. Its last turn is the entry in the run, and the scores belong to it."""
        self._try(self._add, case, records, shown, seconds, scores)

    def _add(self, case: dict, records: list[TurnRecord], shown: str, seconds: float, scores: list[dict]) -> None:
        *earlier, last = records or [_record(case, shown, seconds)]
        shared = {
            "langfuse.environment": "evaluation",
            "langfuse.session.id": f"{self._id}-{item_id(case)}",  # every case has its own database, and so a chat 1
        }
        for record in earlier:
            self._sender.send(record, shared)
        entry = {
            "langfuse.experiment.id": self._id,
            "langfuse.experiment.name": self._name,
            "langfuse.experiment.dataset.id": self._dataset_id,
            "langfuse.experiment.item.id": item_id(case),
            "langfuse.experiment.item.root_observation_id": main_span_id(last.turn_id),
        }
        self._sender.send(last, shared | entry | self._details)
        target = {"trace_id": last.turn_id, "observation_id": main_span_id(last.turn_id), "environment": "evaluation"}
        requests = [
            CreateScoreRequest(id=f"{last.turn_id}-{score['name']}", **target, **score | {"comment": masked(score["comment"])})
            for score in scores
        ]
        response = self._client.api.scores.create(request=requests)
        if getattr(response, "rejected", 0):  # a partly refused batch is not an error for the library
            self.problem = "Langfuse refused some scores"

    def finish(self, result: str, rules: list[str]) -> None:
        """Without this entry, a run was interrupted."""
        text = "\n".join([f"{self._name}: {result}", *rules])
        # Our own text, so it is not masked: the masker takes "claude" for a person.
        end = _record({}, "", 0).model_copy(update={"message": self._name, "reply": text})
        extra = {
            "langfuse.environment": "evaluation",
            "langfuse.session.id": self._id,
            "langfuse.trace.name": "evaluation result",
            "langfuse.trace.tags": [result],
        }
        if self.problem is None:
            self._sender.send(end, extra)
        if not self._sender.close(_CLOSE_S) and self.problem is None:
            self.problem = "not all traces were sent in time"
        elif self._sender.lost and self.problem is None:
            self.problem = f"{self._sender.lost} traces did not arrive"


def _record(case: dict, shown: str, seconds: float) -> TurnRecord:
    """For a case that is not a chat."""
    asked = case.get("turns") or case.get("questions") or [str(case.get("input", ""))]
    return TurnRecord(
        turn_id=uuid.uuid4().hex,
        code="EVAL",
        chat_id=0,
        user_id=case.get("user", "evaluation"),
        started_at=datetime.now(UTC) - timedelta(seconds=seconds),
        message=masked("\n".join(asked)),
        reply=masked(shown),
        duration_ms=int(seconds * 1000),
        status="ok",
    )


def copy(settings: Settings, cases: list[dict]) -> str | None:
    """Only copy the cases, for a new Langfuse. Returns the problem, if there is one."""
    run = start(settings, cases, "", {})
    if run is None:
        return "Langfuse is not set up"
    run._sender.close(0)  # nothing was sent
    return run.problem


def start(settings: Settings, cases: list[dict], name: str, details: dict[str, str]) -> Run | None:
    """None if Langfuse is not set up."""
    sender = build_sender(settings)
    if sender is None:
        return None
    client = Langfuse(
        base_url=settings.langfuse_base_url,
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key.get_secret_value(),
        timeout=REQUEST_S,
        tracing_enabled=False,  # only our own masked records are sent
    )
    run = Run(client, sender, name, details)
    run.copy_cases(cases)
    return run
