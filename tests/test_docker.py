"""The files that start everything with Docker, without Docker."""

import re
import runpy

import pytest

from assistant.config import ROOT, Settings
from assistant.service import _login_help

setup = runpy.run_path(str(ROOT / "deploy" / "langfuse" / "setup.py"))


@pytest.fixture
def folder(tmp_path):
    for name in ("langfuse", "keys", "app"):
        (tmp_path / name).mkdir()
    return tmp_path


def files(folder):
    return {path.name: setup["read"](path) for path in folder.rglob("*.env")}


def test_secrets_are_created_once_and_printed_nowhere(folder, capsys):
    setup["main"](folder, {})
    first = files(folder)
    own = first["langfuse.env"]
    assert own["LANGFUSE_LOGIN_PASSWORD"] == "retail-demo" and len(own["LANGFUSE_ENCRYPTION_KEY"]) == 64
    created = [value for name, value in own.items() if name != "LANGFUSE_LOGIN_PASSWORD"]
    assert len(set(created)) == len(setup["CREATE"]) and all(len(value) >= 32 for value in created)
    assert own["LANGFUSE_DB_PASSWORD"] in first["services.env"]["DATABASE_URL"]
    assert len(first["app.env"]["WEB_JWT_SECRET"]) == 64
    assert set(first["keys.env"]) == {"LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"}

    setup["main"](folder, {"LANGFUSE_SALT": "other", "CHOSEN_LOGIN_PASSWORD": "other"})
    assert files(folder) == first
    assert capsys.readouterr().out == ""


def test_an_earlier_file_and_a_chosen_password_are_taken_over(folder):
    setup["main"](folder, {"LANGFUSE_DB_PASSWORD": "old $x 'y'", "CHOSEN_LOGIN_PASSWORD": "my-password"})
    found = files(folder)
    assert found["langfuse.env"]["LANGFUSE_DB_PASSWORD"] == found["services.env"]["REDIS_AUTH"] == "old $x 'y'"
    assert found["services.env"]["LANGFUSE_INIT_USER_PASSWORD"] == "my-password"


def test_a_password_that_langfuse_refuses_is_not_used(folder):
    setup["main"](folder, {"CHOSEN_LOGIN_PASSWORD": "7-chars"})
    assert files(folder)["services.env"]["LANGFUSE_INIT_USER_PASSWORD"] == "retail-demo"


def test_every_setting_reaches_the_assistant_in_docker():
    text = (ROOT / "compose.yml").read_text("utf-8")
    created = {"LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "WEB_JWT_SECRET"}
    in_image = {"EXECUTIVES_PATH", "TRIOS_PATH"}
    names = set(re.findall(r"^ +([A-Z_]+):", text, re.M))
    assert {name.upper() for name in Settings.model_fields} - created - in_image <= names


def test_a_missing_google_file_is_explained(tmp_path):
    def help_for(path, shown="/home/me/login.json"):
        return _login_help(Settings(_env_file=None, google_application_credentials=str(path), google_login_file=shown))

    assert "delete that folder" in help_for(tmp_path) and "/home/me/login.json" in help_for(tmp_path)
    expired = help_for(tmp_path / "login.json")
    assert "folder" not in expired and "docker compose down" in expired
    assert "docker" not in help_for(tmp_path, None)


def test_ports_are_only_open_on_this_computer():
    for path in ("compose.yml", "deploy/langfuse/compose.yml"):
        ports = re.findall(r'(\S+):3000"?\]?$', (ROOT / path).read_text("utf-8"), re.M)
        ports = [port for port in ports if "http" not in port]
        assert ports and all(port.lstrip('["').startswith("127.0.0.1:") for port in ports)
