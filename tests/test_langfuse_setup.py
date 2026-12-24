"""The `langfuse` command, without Docker."""

import re
import subprocess
from types import SimpleNamespace

import pytest

from assistant import cli, langfuse_setup
from assistant.config import Settings


@pytest.fixture
def docker(monkeypatch, tmp_path):
    """Records the Docker commands. `found` and `code` decide what Docker does."""
    fake = SimpleNamespace(found=True, code=0, commands=[], env=tmp_path / ".env.langfuse")

    def run(command, **kwargs):
        fake.commands.append(command)
        return subprocess.CompletedProcess(command, fake.code)

    def no_settings():
        raise ValueError("the command must work without them")

    monkeypatch.setenv("COLUMNS", "300")
    monkeypatch.setattr(cli, "load_settings", no_settings)
    monkeypatch.setattr(langfuse_setup, "ENV_FILE", fake.env)
    monkeypatch.setattr(langfuse_setup.shutil, "which", lambda name: "/usr/bin/docker" if fake.found else None)
    monkeypatch.setattr(langfuse_setup.subprocess, "run", run)
    return fake


def values(path):
    return dict(line.split("=", 1) for line in path.read_text().splitlines())


def test_start_creates_the_secrets_once(docker, capsys):
    assert cli.main(["langfuse"]) == 0
    out, first = capsys.readouterr().out, docker.env.read_text()
    assert docker.env.stat().st_mode & 0o777 == 0o600
    compose = str(langfuse_setup.COMPOSE_FILE)
    assert docker.commands == [
        ["docker", "compose", "--env-file", str(docker.env), "-f", compose, "up", "-d", "--wait"]
    ]
    for part in ("http://localhost:3100", "developer@example.com", f"LANGFUSE_LOGIN_PASSWORD in {docker.env}"):
        assert part in out
    secret = [value for name, value in values(docker.env).items() if name != "LANGFUSE_BASE_URL"]
    assert len(set(secret)) == 6 and not any(value in out for value in secret)

    assert cli.main(["langfuse"]) == 0
    assert docker.env.read_text() == first


def test_the_file_has_all_that_compose_and_the_settings_need(docker):
    cli.main(["langfuse"])
    needed = set(re.findall(r"\$\{(\w+):\?\}", langfuse_setup.COMPOSE_FILE.read_text()))
    assert needed <= set(values(docker.env))
    assert langfuse_setup.EMAIL in langfuse_setup.COMPOSE_FILE.read_text()
    settings = Settings(_env_file=docker.env)
    assert settings.langfuse_base_url and settings.langfuse_public_key and settings.langfuse_secret_key


def test_with_sudo_the_file_belongs_to_the_user(docker, monkeypatch):
    owners = []
    monkeypatch.setenv("SUDO_UID", "1000")
    monkeypatch.setenv("SUDO_GID", "1001")
    monkeypatch.setattr(langfuse_setup.os, "fchown", lambda file, *owner: owners.append(owner))
    assert cli.main(["langfuse"]) == 0 and owners == [(1000, 1001)]


def test_a_file_that_could_not_be_written_is_not_kept(docker, monkeypatch):
    def full(*args):
        raise OSError("disk full")

    monkeypatch.setenv("SUDO_UID", "1000")
    monkeypatch.setenv("SUDO_GID", "1001")
    monkeypatch.setattr(langfuse_setup.os, "fchown", full)
    assert cli.main(["langfuse"]) == 1 and not docker.env.exists() and docker.commands == []


def test_no_docker(docker, capsys):
    docker.found = False
    assert cli.main(["langfuse"]) == 1
    assert "Docker was not found" in capsys.readouterr().out
    assert docker.commands == [] and not docker.env.exists()  # nothing to send traces to


def test_a_failed_start_keeps_the_secrets(docker, capsys):
    docker.code = 1
    assert cli.main(["langfuse"]) == 1
    out = capsys.readouterr().out
    assert "could not be started" in out and "is running:" not in out and docker.env.exists()


def test_stop(docker, capsys):
    assert cli.main(["langfuse", "--stop"]) == 0
    assert "nothing to stop" in capsys.readouterr().out and docker.commands == []
    docker.env.write_text("LANGFUSE_SALT=x\n")
    assert cli.main(["langfuse", "--stop"]) == 0
    assert docker.commands[0][-1] == "stop" and "Its data stays" in capsys.readouterr().out
