"""Shared Pydantic models. Validator messages are short: the LLM sees them on retry."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field, model_validator

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
TurnStatus = Literal["ok", "partial", "failed", "refused", "stopped", "awaiting_confirmation"]
AnswerFormat = Literal["table", "bullets", "text"]
Depth = Literal["short", "standard", "detailed"]
Rating = Literal["good", "bad"]


class FailureReason(StrEnum):
    bad_sql = "bad_sql"
    no_data = "no_data"
    model_down = "model_down"
    database_down = "database_down"
    limit_reached = "limit_reached"
    blocked = "blocked"
    stopped = "stopped"
    internal_error = "internal_error"


class Label(StrEnum):
    allowed = "allowed"
    off_topic = "off_topic"
    malicious = "malicious"


class Scope(BaseModel):
    """What one user may see. An empty scope is valid and has no access."""

    model_config = ConfigDict(frozen=True)

    user_id: NonEmptyStr
    name: str
    all_brands: bool = False
    brands: tuple[str, ...] = ()

    @property
    def has_access(self) -> bool:
        return self.all_brands or bool(self.brands)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.all_brands and self.brands:
            raise ValueError("set all_brands or brands, not both")
        return self


class GateResult(BaseModel):
    label: Label
    reason: str
    # Required: when it was optional, small models left it out for messages that were clear already.
    question: str = Field(description="The rewritten message, also if it is unchanged. Empty if label is not allowed.")

    @model_validator(mode="before")
    @classmethod
    def _fill(cls, data: Any) -> Any:
        """A refusal needs no question. Without one, it must still count as a refusal, not as a failed check."""
        if isinstance(data, dict) and data.get("label") != Label.allowed:
            return {"question": "", **data}
        return data

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.label != Label.allowed:
            self.question = ""
        elif not self.question.strip():
            raise ValueError("question is required when label is allowed")
        return self


class Reply(BaseModel):
    kind: Literal["answer", "report", "question", "declined"] = Field(
        description="answer: a direct answer. report: only when the user asks for a report. "
        "question: you need the user to clarify. declined: you will not or cannot help."
    )
    text: NonEmptyStr = Field(description="The full text shown to the user.")
    title: str | None = Field(None, description="Report title. Required when kind is report.")
    choices: list[str] = Field(
        default_factory=list,
        description="Options the user can pick. Only when kind is question.",
    )
    missing: str | None = Field(
        None, description="What could not be answered or is incomplete. Null if nothing is."
    )

    version_of: int | None = Field(
        None, description="For a changed report: the number of the saved report it is based on."
    )

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.version_of is not None and self.kind != "report":
            raise ValueError("version_of is only allowed when kind is report")
        if self.kind == "report" and not (self.title or "").strip():
            raise ValueError("a report needs a title")
        if self.choices and self.kind != "question":
            raise ValueError("choices are only allowed when kind is question")
        if self.kind == "question":  # small models name what they ask for here, but nothing is incomplete yet
            self.missing = None
        return self


class QueryResult(BaseModel):
    columns: list[str]
    rows: list[list[Any]] = Field(max_length=100)  # what the model receives; users are shown at most 20
    total_rows: int  # rows the query returned: exact, or only a minimum if it is 1,000, the row limit
    truncated: bool = False  # `rows` is not everything: some were left out, or the row limit was hit
    bytes_scanned: int

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.total_rows < len(self.rows):
            raise ValueError("total_rows is smaller than the number of rows")
        return self


class ReportInfo(BaseModel):
    report_id: int
    title: str
    created_at: datetime
    incomplete: bool = False


class Report(ReportInfo):
    text: str
    chat_id: int
    version_of: int | None = None


class ChatInfo(BaseModel):
    chat_id: int
    title: str
    created_at: datetime
    updated_at: datetime


class Preferences(BaseModel):
    """The answer style a user has saved. None means the standard style."""

    format: AnswerFormat | None = None
    depth: Depth | None = None


class MemoryItem(BaseModel):
    """Something the user asked the assistant to remember. The kinds are in `memory.py`."""

    id: int
    kind: str
    text: str
    updated_at: datetime


class Tone(BaseModel):
    """How replies are worded: a personal tone, or the live company-wide one."""

    text: str
    updated_at: datetime
    version: int | None = None  # None for a personal tone


class ToneVersion(BaseModel):
    """One change of the company-wide tone."""

    version: int
    text: str | None  # None: the built-in tone
    user_id: str
    restored_from: int | None
    created_at: datetime
    live: bool


class ToneView(BaseModel):
    """The tones that concern a user."""

    personal: Tone | None
    company: Tone | None
    can_change_company: bool


class TonePreview(BaseModel):
    """The fixed example answer in the tone that applies now and in a new one."""

    current: str
    new: str


class Suggestion(BaseModel):
    """What ratings of the same question suggest: an example (good) or a test question (bad)."""

    number: int
    kind: Literal["example", "test"]
    question: str  # masked
    queries: list[str] = Field(default_factory=list)  # of the most recent rating, only for an example
    codes: list[str] = Field(default_factory=list)  # of the rated answers
    comments: list[str] = Field(default_factory=list)  # masked
    count: int  # of the ratings
    decided_before: bool = False
    status: Literal["open", "approved", "rejected", "withdrawn"] = "open"


class PendingDeletion(BaseModel):
    request_id: int
    reports: list[ReportInfo] = Field(min_length=1)

    @computed_field
    @property
    def needs_number(self) -> bool:
        return len(self.reports) > 10


class Step(BaseModel):
    """One step in a trace."""

    kind: str
    name: str
    detail: dict[str, Any] = Field(default_factory=dict)
    start_ms: int = 0  # after the start of the turn; 0 in records from before this was stored
    duration_ms: int = 0
    error: str | None = None


# The kind of the trace step that marks the record of a tone preview, which is no question.
PREVIEW_STEP = "preview"


class TurnRecord(BaseModel):
    turn_id: str
    code: str
    chat_id: int
    user_id: str
    started_at: datetime
    message: str  # masked
    question: str | None = None
    label: Label | None = None
    steps: list[Step] = Field(default_factory=list)
    model: str | None = None
    input_tokens: int = 0
    cached_tokens: int = 0  # part of input_tokens, read from the provider's cache
    output_tokens: int = 0
    cost_usd: float | None = None
    bytes_scanned: int = 0
    duration_ms: int = 0
    status: TurnStatus
    failure: FailureReason | None = None
    reply: str | None = None
    tone: str = ""  # which tone applied, never its text
    memory: list[str] = Field(default_factory=list)  # kind and number of what applied, never the text

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.status == "failed" and self.failure is None:
            raise ValueError("a failed turn needs a failure reason")
        return self


class TurnResult(BaseModel):
    status: TurnStatus
    reply: Reply | None = None
    pending_deletion: PendingDeletion | None = None
    message: str | None = None
    code: str | None = None
    saved_report_id: int | None = None
    answer_id: str | None = None  # set only if the answer can be rated
    offer: str | None = None  # to show below every kind of reply: an offer, or what was saved to the memory

    @model_validator(mode="after")
    def _check(self) -> Self:
        if sum(v is not None for v in (self.reply, self.pending_deletion, self.message)) != 1:
            raise ValueError("set exactly one of reply, pending_deletion, message")
        if self.status == "failed" and not self.code:
            raise ValueError("a failed result needs a code")
        return self
