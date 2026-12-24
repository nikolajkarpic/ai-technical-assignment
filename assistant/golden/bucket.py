"""The Golden Bucket: analysts' examples (question, SQL, report), and the search for those that fit a question.

Searches by meaning with an embedding model. If that is not possible, by words. A problem in here never stops an
answer: it only means fewer examples, or none.
"""

import asyncio
import logging
import math
import re
import time
import tomllib
from datetime import date
from operator import mul
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, ValidationError
from pydantic_ai import Embedder
from pydantic_ai.embeddings.google import GoogleEmbeddingModel, GoogleEmbeddingSettings
from pydantic_ai.providers.google import GoogleProvider

from assistant.config import Settings
from assistant.golden.brands import brands_in
from assistant.models import NonEmptyStr

logger = logging.getLogger(__name__)

_PAUSE_S = 60  # after a failure of the embedding model
_DIMENSIONS = 768
_WORD = re.compile(r"[^\W_]+")
_COMMON_WORDS = frozenset(
    "a about all an and any are as at be by can could did do does each for from give had has have how i in is it its "
    "last many me more much my of on or our please show than that the their them there these they this those to us was "
    "we were what when which who whose why will with would year month quarter you your".split()
)

_clock = time.monotonic  # tests replace it


class Trio(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: NonEmptyStr
    question: NonEmptyStr
    also_asked: list[NonEmptyStr] = Field(default_factory=list)  # for the search only
    sql: NonEmptyStr
    report: NonEmptyStr
    definitions: list[NonEmptyStr]
    status: Literal["draft", "approved", "retired"]
    author: NonEmptyStr
    version: PositiveInt
    checked_on: date
    not_brands: list[NonEmptyStr] = Field(default_factory=list)  # brand names that are normal words here

    @property
    def wordings(self) -> list[str]:
        return [self.question, *self.also_asked]

    @property
    def brands(self) -> list[str]:
        """The brand names in it that nobody has confirmed as normal words."""
        confirmed = {word.casefold() for word in self.not_brands}
        found = [name for text in (*self.wordings, self.report) for name in brands_in(text)]
        found += brands_in(self.sql, sql=True)
        return [name for name in dict.fromkeys(found) if name.casefold() not in confirmed]


class Match(BaseModel):
    trio: Trio
    similarity: float


class Search(BaseModel):
    method: Literal["meaning", "words", "none"] = "none"
    matches: list[Match] = Field(default_factory=list)  # best first, all above the minimum
    closest: Match | None = None  # also when it is below the minimum


def _load(settings: Settings) -> tuple[list[Trio], list[str], list[str]]:
    """The approved trios, what is wrong with the file, and which trios are refused because they name a brand."""
    name = settings.trios_path.name
    try:
        entries: Any = tomllib.loads(settings.trios_path.read_text(encoding="utf-8")).get("trio", [])
    except (OSError, ValueError) as error:  # ValueError: not UTF-8 or not TOML
        return [], [f"The analyst examples in {name} could not be read ({type(error).__name__})."], []
    if not isinstance(entries, list):
        return [], [f"The analyst examples in {name} must be written as [[trio]]."], []
    trios, problems, refused = {}, [], []
    for number, entry in enumerate(entries, 1):
        if isinstance(entry, dict) and entry.get("status") in ("draft", "retired"):
            continue  # a draft may be incomplete, and that is nobody's problem yet
        try:
            trio = Trio.model_validate(entry)
        except ValidationError as error:
            fields = ", ".join(sorted({str(detail["loc"][0]) for detail in error.errors() if detail["loc"]}))
            problems.append(f"Example {number} in {name} is skipped. Check: {fields or 'its format'}.")
            continue
        if trio.id in trios:
            problems.append(f"Example {number} in {name} is skipped, because its id is used twice.")
            continue
        if brands := trio.brands:
            refused.append(f'Example "{trio.id}" is not used, because it names a brand: {", ".join(brands)}.')
            continue
        trios[trio.id] = trio
    return list(trios.values()), problems, refused


def _build_embedder(settings: Settings) -> Embedder | None:
    if settings.gemini_api_key is None:
        return None
    provider = GoogleProvider(api_key=settings.gemini_api_key.get_secret_value())
    # "raw": without the prefix that PydanticAI adds. The minimum similarity was measured this way.
    options = GoogleEmbeddingSettings(dimensions=_DIMENSIONS, google_task="raw")
    return Embedder(GoogleEmbeddingModel(settings.embedding_model, provider=provider), settings=options)


def _unit(vector: Any) -> list[float]:
    length = math.hypot(*vector)
    if not length or not math.isfinite(length):
        raise ValueError("an embedding without a direction")
    return [value / length for value in vector]


def _words(text: str) -> frozenset[str]:
    """Compared without a plural s."""
    words = (word for word in _WORD.findall(text.casefold()) if word not in _COMMON_WORDS and not word.isdigit())
    return frozenset(word[:-1] if len(word) > 3 and word.endswith("s") else word for word in words)


def _same_wording(left: str, right: str) -> bool:
    return _WORD.findall(left.casefold()) == _WORD.findall(right.casefold())


def _overlap(left: frozenset[str], right: frozenset[str]) -> float:
    """At most 0.5 for one word in common: "How many customers do we have?" is not "Show me the top customers"."""
    return 2 * len(left & right) / max(len(left) + len(right), 4)


class Bucket:
    def __init__(self, settings: Settings, embedder: Embedder | None = None):
        self._settings = settings
        # Executives see `problems` when the assistant starts. `refused` is for developers only.
        self._trios, self.problems, self.refused = _load(settings) if settings.use_golden_bucket else ([], [], [])
        for problem in (*self.problems, *self.refused):
            logger.warning(problem)
        self._embedder = embedder or (_build_embedder(settings) if self._trios else None)
        self._vectors: list[list[list[float]]] | None = None  # per trio and wording
        self._paused_until = -math.inf

    @property
    def by_meaning(self) -> bool:
        """Whether it searches by meaning, and by words only as a backup."""
        return self._embedder is not None

    async def find(self, question: str) -> Search:
        """The examples that fit a masked question. Raises only when cancelled."""
        if not self._trios:
            return Search()
        if self._embedder is not None and _clock() >= self._paused_until:
            try:
                async with asyncio.timeout(self._settings.examples_timeout_s):
                    return self._rank("meaning", await self._by_meaning(question), self._settings.min_similarity)
            except Exception as error:  # not CancelledError, which is a BaseException
                logger.warning("Searching examples by meaning failed: %s", type(error).__name__)
                self._paused_until = _clock() + _PAUSE_S
        words = _words(question)
        scores = [
            max(1.0 if _same_wording(question, text) else _overlap(words, _words(text)) for text in trio.wordings)
            for trio in self._trios
        ]
        return self._rank("words", scores, self._settings.min_word_similarity)

    async def _by_meaning(self, question: str) -> list[float]:
        # The trios are sent with the first question, so that it needs one request too.
        wordings = [] if self._vectors else [text for trio in self._trios for text in trio.wordings]
        result = await self._embedder.embed_query([question, *wordings])
        first, *others = [_unit(vector) for vector in result.embeddings]
        if len(others) != len(wordings):
            raise ValueError("the number of embeddings is wrong")
        if wordings:
            rest = iter(others)
            self._vectors = [[next(rest) for _ in trio.wordings] for trio in self._trios]
        return [max(sum(map(mul, first, vector)) for vector in vectors) for vectors in self._vectors]

    def _rank(self, method: Literal["meaning", "words"], scores: list[float], minimum: float) -> Search:
        pairs = zip(self._trios, scores, strict=True)
        ranked = sorted(
            (Match(trio=trio, similarity=round(min(max(score, 0.0), 1.0), 3)) for trio, score in pairs),
            key=lambda match: -match.similarity,  # equal ones stay in the order of the file
        )
        matches = [match for match in ranked if match.similarity >= minimum][: self._settings.max_examples]
        return Search(method=method, matches=matches, closest=ranked[0])
