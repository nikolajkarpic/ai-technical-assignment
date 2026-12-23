import socket

import pytest
from pydantic_ai import Agent, DeferredToolRequests

from assistant.models import Reply
from tests.conftest import FakeRunner, scripted_model


def test_network_is_blocked():
    with pytest.raises(RuntimeError, match="Network is blocked"):
        socket.create_connection(("127.0.0.1", 9), timeout=1)


async def test_scripted_model_records_what_it_received():
    seen = []
    model = scripted_model(
        0.0, ("lookup", {"key": "a"}), {"kind": "answer", "text": "done"}, seen=seen
    )
    agent = Agent(model, instructions="INSTRUCTION-MARK", output_type=[Reply, DeferredToolRequests])

    @agent.tool_plain
    def lookup(key: str) -> str:
        return 'TOOL-"RESULT"\nPetrović'

    result = await agent.run("PROMPT-MARK")

    assert result.output.text == "done"
    assert "INSTRUCTION-MARK" in seen[0] and "PROMPT-MARK" in seen[0]
    assert 'TOOL-"RESULT"\nPetrović' not in seen[0]
    assert 'TOOL-"RESULT"\nPetrović' in seen[1]
    with pytest.raises(AssertionError, match="used up"):
        await agent.run("again")


def test_fake_runner(fake_runner):
    assert isinstance(fake_runner, FakeRunner)
    fake_runner.dry_runs = [5, ValueError("boom")]
    assert fake_runner.client.query("a").total_bytes_processed == 5
    with pytest.raises(ValueError):
        fake_runner.client.query("b")
    assert fake_runner.execute_query("c").empty
    assert (fake_runner.dry_run_sql, fake_runner.executed) == (["a", "b"], ["c"])


def test_demo_scopes(ceo, diesel, ck):
    assert ceo.all_brands
    assert diesel.brands == ("Diesel",)
    assert len(ck.brands) == 3
