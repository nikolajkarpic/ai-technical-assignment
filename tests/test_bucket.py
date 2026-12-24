"""The Golden Bucket: loading trios, and finding them by meaning and by words."""

import asyncio

import pytest
from pydantic_ai import Embedder
from pydantic_ai.embeddings import EmbeddingResult, TestEmbeddingModel

from assistant.golden import bucket as module
from assistant.golden.bucket import Bucket

TRIO = """
[[trio]]
id = "{id}"
question = "{question}"
also_asked = [{also}]
sql = "SELECT 1"
report = "Method"
definitions = ["revenue"]
status = "{status}"
author = "sample"
version = 2
checked_on = 2026-12-23
"""


def trio(id, question, also="", status="approved"):
    return TRIO.format(id=id, question=question, also=also, status=status)


STATES = trio("states", "Compare customer spending in two states", '"How do shoppers in two regions differ?"')
CHURN = trio("churn", "Why did customer churn change?")


class FakeEmbedding(TestEmbeddingModel):
    """Texts point in the direction given in `known`, all others in one of their own."""

    def __init__(self, known, error=None, wait=0):
        super().__init__()
        self.known, self.error, self.wait, self.calls = known, error, wait, []

    async def embed(self, inputs, *, input_type, settings=None):
        inputs = [inputs] if isinstance(inputs, str) else list(inputs)
        self.calls.append(inputs)
        await asyncio.sleep(self.wait)
        if self.error:
            raise self.error
        vectors = [self.known.get(text, (0, 0, 1)) for text in inputs]
        return EmbeddingResult(vectors, inputs=inputs, input_type=input_type, model_name="t", provider_name="t")


@pytest.fixture
def make(settings, tmp_path):
    def build(text, known=None, error=None, wait=0, **changes):
        path = tmp_path / "trios.toml"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        model = FakeEmbedding(known or {}, error, wait)
        used = settings.model_copy(update={"trios_path": path, "use_golden_bucket": True, **changes})
        return Bucket(used, Embedder(model) if known is not None or error or wait else None), model

    return build


def ids(search):
    return [match.trio.id for match in search.matches]


KNOWN = {
    "Compare customer spending in two states": (1, 0, 0),
    "How do shoppers in two regions differ?": (0.6, 0.8, 0),
    "Why did customer churn change?": (0, 1, 0),
    "Texas against Ohio?": (3, 0, 0),  # the length does not matter
    "Regions?": (0.6, 0.8, 0),
}


async def test_by_meaning(make):
    bucket, model = make(STATES + CHURN, KNOWN)
    search = await bucket.find("Texas against Ohio?")
    assert (search.method, ids(search), search.matches[0].similarity) == ("meaning", ["states"], 1)
    # The closest wording counts, and the best match comes first.
    search = await bucket.find("Regions?")
    assert ids(search) == ["states", "churn"] and search.matches[1].similarity == 0.8
    assert len(model.calls[0]) == 4 and model.calls[1] == ["Regions?"]  # the trios are sent once


async def test_nothing_similar_names_the_closest(make):
    search = await make(STATES + CHURN, KNOWN)[0].find("Hello")
    assert (search.method, search.matches) == ("meaning", []) and search.closest.similarity == 0


async def test_at_most_the_configured_number(make):
    text = "".join(trio(f"t{n}", "Same question") for n in range(5))
    known = {"Same question": (1, 0), "Q": (1, 0)}
    assert ids(await make(text, known)[0].find("Q")) == ["t0", "t1", "t2"]
    assert ids(await make(text, known, max_examples=1)[0].find("Q")) == ["t0"]


async def test_only_approved(make):
    text = trio("a", "Revenue by month", status="draft") + trio("b", "Revenue by month", status="retired")
    assert (await make(text)[0].find("Revenue by month")).method == "none"


async def test_drafts_are_ignored_without_a_message(make, caplog):
    draft = trio("states", "Diesel?", status="draft").replace('report = "Method"', 'report = ""')
    retired = '\n[[trio]]\nstatus = "retired"\n'
    bucket, _ = make(draft + retired + STATES)  # an approved trio may have the id of a draft
    assert (bucket.problems, bucket.refused, caplog.text) == ([], [], "")
    assert ids(await bucket.find("Compare spending in two states")) == ["states"]


@pytest.mark.parametrize(
    "change",
    [
        ("Why did customer churn change?", "Why did churn change at diesel?"),
        ("also_asked = []", 'also_asked = ["Churn at Diesel?"]'),
        ("SELECT 1", "SELECT 1 AS diesel_revenue"),
        ("Method", "Compare it with Diesel."),
    ],
)
async def test_a_trio_with_a_brand_is_refused(make, caplog, change):
    bucket, _ = make(CHURN.replace(*change) + STATES)
    assert (await bucket.find("Why did customer churn change?")).matches == []
    assert ids(await bucket.find("Compare spending in two states")) == ["states"]
    [reason] = bucket.refused
    assert "churn" in reason and "diesel" in reason.lower() and reason in caplog.text
    assert bucket.problems == []  # executives see these


async def test_not_brands_allows_only_that_word(make):
    text = CHURN.replace("Method", "Fashion at Diesel") + 'not_brands = ["fashion"]\n'
    [reason] = make(text)[0].refused
    assert "Diesel" in reason and "Fashion" not in reason
    bucket, _ = make(text.replace(" at Diesel", " sales"))
    assert bucket.refused == [] and ids(await bucket.find("Why did customer churn change?")) == ["churn"]


@pytest.mark.parametrize("problem", [{"error": RuntimeError("secret")}, {"wait": 5, "examples_timeout_s": 0.05}])
async def test_words_when_the_model_fails(make, monkeypatch, caplog, problem):
    now = [100.0]
    monkeypatch.setattr(module, "_clock", lambda: now[0])
    bucket, model = make(STATES + CHURN, **problem)
    for _ in range(2):
        search = await bucket.find("Compare the spending of customers in the states Texas and Ohio")
        assert (search.method, ids(search)) == ("words", ["states"])
    assert len(model.calls) == 1 and "secret" not in caplog.text  # not tried again for a while
    now[0] += 61
    await bucket.find("Hello")
    assert len(model.calls) == 2


@pytest.mark.parametrize("vectors", [{"Q": (0, 0, 0)}, {"Q": (float("nan"), 0, 0)}, {"Q": (1, 0)}])
async def test_strange_embeddings_do_no_harm(make, vectors):
    assert (await make(CHURN, vectors)[0].find("Q")).matches == []


async def test_a_gemini_key_is_not_needed(make):
    bucket, _ = make(STATES + CHURN, gemini_api_key=None)
    assert ids(await bucket.find("Why did churn change?")) == ["churn"]
    assert (await bucket.find("What is the average age?")).matches == []
    assert (await bucket.find("?!")).matches == []


async def test_one_word_in_common_is_not_enough(make):
    bucket, _ = make(trio("top", "Show me the top customers") + trio("months", "Show me sales month by month"))
    for question, closest in (("How many customers do we have?", "top"), ("What were our sales last month?", "months")):
        search = await bucket.find(question)
        assert (search.matches, search.closest.trio.id, search.closest.similarity) == ([], closest, 0.5)
    assert ids(await bucket.find("Who are our top customers?")) == ["top"]
    assert ids(await bucket.find("show me sales month by month")) == ["months"]  # the same wording always fits


async def test_a_damaged_trio_is_skipped(make):
    broken = CHURN.replace("version = 2", 'version = "secret"')
    bucket, _ = make(broken + STATES + STATES + "\n[[trio]]\nid = 3\n")
    assert ids(await bucket.find("Compare spending in two states")) == ["states"]
    assert len(bucket.problems) == 3 and "version" in bucket.problems[0] and "secret" not in "".join(bucket.problems)


@pytest.mark.parametrize("text", [None, "", "not toml [", "trio = 5"])
async def test_no_usable_file(make, text):
    bucket, _ = make(text)
    assert (await bucket.find("Why did churn change?")).method == "none"
    assert len(bucket.problems) == (0 if text == "" else 1)


async def test_switched_off(make):
    bucket, model = make(CHURN, KNOWN, use_golden_bucket=False)
    assert (await bucket.find("Why did customer churn change?")).method == "none" and not model.calls


async def test_a_stop_is_passed_on(make):
    task = asyncio.create_task(make(CHURN, wait=5)[0].find("Q"))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
