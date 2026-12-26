"""Settings from the environment and .env, and the demo executives' data scopes."""

import json
import logging
import os
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Self

from pydantic import (
    AfterValidator,
    BeforeValidator,
    Field,
    PositiveFloat,
    PositiveInt,
    SecretStr,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from assistant.models import NonEmptyStr, Scope

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent


def _blank_to_none(value: Any) -> Any:
    raw = value.get_secret_value() if isinstance(value, SecretStr) else value
    return None if isinstance(raw, str) and not raw.strip() else value


def _split_list(value: Any) -> Any:
    """Accept `a,b` as well as a JSON list."""
    if not isinstance(value, str):
        return value
    if value.lstrip().startswith("["):
        return json.loads(value)
    return [part.strip() for part in value.split(",") if part.strip()]


OptionalSecret = Annotated[SecretStr | None, BeforeValidator(_blank_to_none)]
OptionalStr = Annotated[str | None, BeforeValidator(_blank_to_none)]
# NoDecode: pydantic-settings would otherwise insist on JSON.
ModelList = Annotated[list[NonEmptyStr], NoDecode, BeforeValidator(_split_list), Field(min_length=1)]
RepoPath = Annotated[Path, AfterValidator(lambda path: ROOT / path)]  # absolute paths stay as they are


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT / ".env", ROOT / ".env.langfuse"),  # the second one is created with Langfuse
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        allow_inf_nan=False,
        hide_input_in_errors=True,  # a validation error would otherwise print the raw API keys
    )

    google_cloud_project: str = ""
    google_application_credentials: OptionalStr = None
    google_login_file: OptionalStr = None  # in Docker only: where that file is on the computer, for messages
    gemini_api_key: OptionalSecret = None
    anthropic_api_key: OptionalSecret = None

    # Optional. Without all three, traces are only written to the local file.
    langfuse_base_url: OptionalStr = None
    langfuse_public_key: OptionalStr = None
    langfuse_secret_key: OptionalSecret = None
    web_jwt_secret: OptionalSecret = None  # web chat only, checked when the API starts
    api_host: NonEmptyStr = "127.0.0.1"  # only this computer. Docker needs another one, without opening the port

    main_models: ModelList = [
        "claude-sonnet-5-6",
        "gemini-helium",
        "gemini-4-hydrogen",
        "gemini-3.5-flash-lite",
        "claude-haiku-5-5",
    ]
    gate_models: ModelList = ["claude-haiku-5-5", "gemini-3.5-flash-lite", "gemini-helium"]

    max_queries: PositiveInt = 6
    max_corrections: PositiveInt = 2
    max_bytes_per_query: PositiveInt = 500_000_000
    max_tokens_per_question: PositiveInt = 1_000_000  # often 10,000 to 50,000, far more late in a long chat
    turn_timeout_s: PositiveFloat = 120
    query_phase_s: PositiveFloat = 100
    max_message_chars: PositiveInt = 2000
    history_turns: PositiveInt = 10
    attacks_before_block: PositiveInt = 3
    attack_window_minutes: PositiveInt = 60
    block_minutes: PositiveInt = 15
    off_topic_before_pause: PositiveInt = 5
    pause_minutes: PositiveInt = 5
    blocking_enabled: bool = True
    requests_before_offer: PositiveInt = 3  # for the same style, before we offer to always use it

    use_golden_bucket: bool = True
    max_examples: PositiveInt = 3
    min_similarity: float = Field(0.76, ge=0, le=1)  # by meaning, measured for this embedding model
    min_word_similarity: float = Field(0.55, ge=0, le=1)
    embedding_model: NonEmptyStr = "gemini-embedding-2"
    examples_timeout_s: PositiveFloat = 2

    database_path: RepoPath = Path("data/assistant.db")
    trace_path: RepoPath = Path("logs/traces.jsonl")
    executives_path: RepoPath = Path("executives.toml")
    trios_path: RepoPath = Path("golden_bucket/trios.toml")

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.query_phase_s >= self.turn_timeout_s:
            raise ValueError("query_phase_s must be below turn_timeout_s")
        return self


@lru_cache(maxsize=1)
def load_settings() -> Settings:
    return Settings()


def export_google_env(settings: Settings) -> None:
    """Give the Google library our .env values. It only reads the process environment."""
    for name, value in (
        ("GOOGLE_CLOUD_PROJECT", settings.google_cloud_project),
        ("GOOGLE_APPLICATION_CREDENTIALS", settings.google_application_credentials),
    ):
        if value and not os.environ.get(name):
            os.environ[name] = value


def _to_scope(user_id: str, entry: Any) -> Scope:
    """Turn one entry into a Scope. Anything unexpected gives no access."""
    if not user_id or user_id != user_id.strip():
        # Scope strips its user_id, so " ceo" must not come out as "ceo".
        return Scope(user_id="unknown", name="unknown")
    no_access = Scope(user_id=user_id, name=user_id)
    if not isinstance(entry, dict):
        return no_access

    name = entry.get("name", user_id)
    if not isinstance(name, str) or not name.strip():
        return no_access
    all_brands = entry.get("all_brands", False)
    if all_brands is True and "brands" not in entry:
        return Scope(user_id=user_id, name=name, all_brands=True)
    brands = entry.get("brands")
    if (
        all_brands is False
        and isinstance(brands, list)
        and all(isinstance(brand, str) and brand.strip() for brand in brands)
    ):
        return Scope(user_id=user_id, name=name, brands=tuple(brands))
    return Scope(user_id=user_id, name=name)


def list_executives(settings: Settings) -> list[Scope]:
    """All entries in the file, including those without access. An unreadable file gives none."""
    try:
        entries = tomllib.loads(settings.executives_path.read_text(encoding="utf-8")).get("executives")
    except (OSError, ValueError) as error:  # ValueError covers bad TOML and bad encoding
        logger.error("Cannot read the executives file, nobody has access: %s", error)
        return []
    if not isinstance(entries, dict):
        return []
    return [_to_scope(user_id, entry) for user_id, entry in entries.items()]


def load_scope(user_id: str, settings: Settings) -> Scope:
    for scope in list_executives(settings):
        if scope.user_id == user_id:
            return scope
    return _to_scope(user_id, None)
