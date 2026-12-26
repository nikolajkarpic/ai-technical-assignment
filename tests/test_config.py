import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from assistant import config
from assistant.config import ROOT, Settings, export_google_env, list_executives, load_scope

SECRET = "secret-key-value"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in list(os.environ):
        if name.lower() in Settings.model_fields:
            monkeypatch.delenv(name)


def make(**values) -> Settings:
    return Settings(_env_file=None, **values)


def with_executives(tmp_path: Path, text: str) -> Settings:
    path = tmp_path / "executives.toml"
    path.write_text(text, encoding="utf-8")
    return make(executives_path=path)


def test_defaults():
    s = make()
    assert s.google_cloud_project == ""
    assert s.gemini_api_key is s.anthropic_api_key is s.google_application_credentials is None
    assert s.web_jwt_secret is None
    assert s.main_models == [
        "claude-sonnet-5-6",
        "gemini-helium",
        "gemini-4-hydrogen",
        "gemini-3.5-flash-lite",
        "claude-haiku-5-5",
    ]
    assert s.gate_models == ["claude-haiku-5-5", "gemini-3.5-flash-lite", "gemini-helium"]
    assert (s.max_queries, s.max_corrections, s.max_bytes_per_query) == (6, 2, 500_000_000)
    assert (s.turn_timeout_s, s.query_phase_s) == (120, 100)
    assert (s.max_message_chars, s.history_turns) == (2000, 10)
    assert (s.attacks_before_block, s.attack_window_minutes, s.block_minutes) == (3, 60, 15)
    assert (s.off_topic_before_pause, s.pause_minutes, s.blocking_enabled) == (5, 5, True)
    assert s.requests_before_offer == 3
    assert s.database_path == ROOT / "data/assistant.db"
    assert s.trace_path == ROOT / "logs/traces.jsonl"
    assert s.executives_path == ROOT / "executives.toml"
    assert Settings.model_config["env_file"] == (ROOT / ".env", ROOT / ".env.langfuse")


def test_environment_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("MAX_QUERIES", "3")
    monkeypatch.setenv("BLOCKING_ENABLED", "false")
    monkeypatch.setenv("DATABASE_PATH", "other/a.db")
    monkeypatch.setenv("TRACE_PATH", str(tmp_path / "t.jsonl"))
    s = make()
    assert s.max_queries == 3
    assert s.blocking_enabled is False
    assert s.database_path == ROOT / "other/a.db"
    assert s.trace_path == tmp_path / "t.jsonl"


def test_env_file(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text(f"GEMINI_API_KEY={SECRET}\nANTHROPIC_API_KEY=\nMAIN_MODELS=a,b\nSOMETHING_ELSE=1\n", "utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "")  # empty is not set, so the file wins
    s = Settings(_env_file=env)
    assert s.gemini_api_key.get_secret_value() == SECRET
    assert s.anthropic_api_key is None
    assert s.main_models == ["a", "b"]


def test_load_settings_is_cached(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    config.load_settings.cache_clear()
    try:
        assert config.load_settings() is config.load_settings()
    finally:
        config.load_settings.cache_clear()


@pytest.mark.parametrize("value", ["a,b", " a , b, ", '["a", "b"]'])
def test_lists_from_environment(monkeypatch, value):
    monkeypatch.setenv("MAIN_MODELS", value)
    monkeypatch.setenv("GATE_MODELS", value)
    s = make()
    assert s.main_models == s.gate_models == ["a", "b"]


@pytest.mark.parametrize("value", [",", "[]", "[a,b", "[1]"])
def test_bad_lists_rejected(monkeypatch, value):
    monkeypatch.setenv("MAIN_MODELS", value)
    with pytest.raises(ValidationError):
        make()


@pytest.mark.parametrize("value", ["", "  "])
@pytest.mark.parametrize(
    "name", ["gemini_api_key", "anthropic_api_key", "web_jwt_secret", "google_application_credentials"]
)
def test_empty_counts_as_missing(monkeypatch, name, value):
    assert getattr(make(**{name: value}), name) is None
    monkeypatch.setenv(name.upper(), value)
    assert getattr(make(), name) is None


def test_keys_are_not_visible(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    monkeypatch.setenv("WEB_JWT_SECRET", SECRET)
    s = make()
    assert s.gemini_api_key.get_secret_value() == s.web_jwt_secret.get_secret_value() == SECRET
    assert SECRET not in repr(s) + str(s) + s.model_dump_json()

    monkeypatch.setenv("QUERY_PHASE_S", "500")
    with pytest.raises(ValidationError) as error:
        make()
    assert SECRET not in str(error.value)


@pytest.mark.parametrize(
    "name",
    [
        "max_queries",
        "max_corrections",
        "max_bytes_per_query",
        "turn_timeout_s",
        "query_phase_s",
        "max_message_chars",
        "history_turns",
        "attacks_before_block",
        "requests_before_offer",
        "attack_window_minutes",
        "block_minutes",
        "off_topic_before_pause",
        "pause_minutes",
    ],
)
@pytest.mark.parametrize("value", ["0", "-1", "inf", "x"])
def test_invalid_limits_rejected(monkeypatch, name, value):
    monkeypatch.setenv(name.upper(), value)
    with pytest.raises(ValidationError, match=name):
        make()


def test_query_phase_must_be_below_turn_timeout():
    for values in ({"query_phase_s": 120}, {"turn_timeout_s": 90}):
        with pytest.raises(ValidationError, match="below turn_timeout_s"):
            make(**values)


def test_demo_executives():
    s = make()
    assert [e.user_id for e in list_executives(s)] == [
        "ceo",
        "calvin_klein_manager",
        "diesel_manager",
    ]
    ceo = load_scope("ceo", s)
    assert (ceo.name, ceo.all_brands, ceo.brands) == ("CEO", True, ())
    calvin = load_scope("calvin_klein_manager", s)
    assert not calvin.all_brands
    assert calvin.brands == ("Calvin Klein", "Calvin Klein Jeans", "Calvin Klein Performance")
    diesel = load_scope("diesel_manager", s)
    assert not diesel.all_brands
    assert diesel.brands == ("Diesel",)


@pytest.mark.parametrize("user_id", ["nobody", "CEO", " ceo", "ceo ", "", "  "])
def test_unknown_user_has_no_access(user_id):
    scope = load_scope(user_id, make())
    assert not scope.has_access
    assert scope.user_id != "ceo"


@pytest.mark.parametrize(
    "entry",
    [
        "",
        "all_brands = false",
        'all_brands = "true"',
        "all_brands = 1",
        "all_brands = [true]",
        "brands = []",
        'all_brands = true\nbrands = ["Diesel"]',
        "all_brands = true\nbrands = []",
        'all_brands = "false"\nbrands = ["Diesel"]',
        'brands = "Diesel"',
        'brands = ["Diesel", ""]',
        'brands = ["Diesel", "  "]',
        'brands = ["Diesel", 1]',
        'brands = [["Diesel"]]',
        "brands = {Diesel = true}",
        "name = 5\nall_brands = true",
        'name = ""\nbrands = ["Diesel"]',
    ],
)
def test_bad_entry_has_no_access_and_leaves_others_alone(tmp_path, entry):
    s = with_executives(
        tmp_path, f'[executives.bad]\n{entry}\n[executives.good]\nname = "Good"\nbrands = ["Diesel"]\n'
    )
    assert not load_scope("bad", s).has_access
    assert load_scope("good", s).brands == ("Diesel",)
    assert [e.has_access for e in list_executives(s)] == [False, True]


def test_entries_that_are_not_tables_or_have_blank_ids(tmp_path):
    s = with_executives(
        tmp_path,
        '[executives]\nbad = true\n"" = {all_brands = true}\n" ceo " = {all_brands = true}\n'
        'good = {brands = ["Diesel"]}\n',
    )
    assert [e.has_access for e in list_executives(s)] == [False, False, False, True]
    for user_id in ("bad", "", " ceo ", "ceo", "unknown"):
        assert not load_scope(user_id, s).has_access


@pytest.mark.parametrize("text", ["", "not toml [", "executives = 1", "executives = [1]"])
def test_unusable_file_gives_nobody_access(tmp_path, text):
    s = with_executives(tmp_path, text)
    assert list_executives(s) == []
    assert not load_scope("ceo", s).has_access


def test_missing_file_gives_nobody_access(tmp_path):
    s = make(executives_path=tmp_path / "missing.toml")
    assert list_executives(s) == []
    assert not load_scope("ceo", s).has_access


def test_export_google_env(monkeypatch):
    project, credentials = "GOOGLE_CLOUD_PROJECT", "GOOGLE_APPLICATION_CREDENTIALS"
    # A private copy, so nothing set here leaks into other tests.
    env = {credentials: ""}
    monkeypatch.setattr(config.os, "environ", env)

    export_google_env(make())
    assert env == {credentials: ""}

    s = make(google_cloud_project="p", google_application_credentials="/key.json")
    assert env == {credentials: ""}  # creating settings changes nothing
    export_google_env(s)
    assert env == {project: "p", credentials: "/key.json"}

    export_google_env(make(google_cloud_project="other", google_application_credentials="/x.json"))
    assert env == {project: "p", credentials: "/key.json"}
