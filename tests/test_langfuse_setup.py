"""The `langfuse` command, without Docker."""

import os
import shlex
import subprocess
from types import SimpleNamespace

import pytest
from dotenv import dotenv_values

from assistant import cli, langfuse_setup
from assistant.config import Settings


@pytest.fixture
def docker(monkeypatch, tmp_path):
    """Records the Docker commands. `found` and `code` decide what Docker does."""
    fake = SimpleNamespace(found=True, code=0, commands=[], env=tmp_path / ".env.langfuse")

    def run(command, **kwargs):
        fake.commands.append(command)
        return subprocess.CompletedProcess(command, fake.code, stdout=CREATED)

    def no_settings():
        raise ValueError("the command must work without them")

    monkeypatch.setenv("COLUMNS", "300")
    monkeypatch.setattr(cli, "load_settings", no_settings)
    monkeypatch.delenv("LANGFUSE_PORT", raising=False)
    monkeypatch.setattr(langfuse_setup, "ROOT", tmp_path)  # without a .env
    monkeypatch.setattr(langfuse_setup, "ENV_FILE", fake.env)
    monkeypatch.setattr(langfuse_setup.shutil, "which", lambda name: "/usr/bin/docker" if fake.found else None)
    monkeypatch.setattr(langfuse_setup.subprocess, "run", run)
    return fake


CREATED = "LANGFUSE_PUBLIC_KEY=pk-lf-1\nLANGFUSE_SECRET_KEY=sk-lf-1\nLANGFUSE_LOGIN_PASSWORD=retail-demo\n"


def test_start_saves_the_secrets_that_docker_created_once(docker, capsys):
    assert cli.main(["langfuse"]) == 0
    out, first = capsys.readouterr().out, docker.env.read_text("utf-8")
    assert os.name == "nt" or docker.env.stat().st_mode & 0o777 == 0o600  # Windows has no such rights
    start = ["docker", "compose", "-f", str(langfuse_setup.COMPOSE_FILE), "up", "-d", "--wait"]
    assert docker.commands[0] == start and docker.commands[1][-2:] == ["cat", "/secrets/langfuse.env"]
    for part in ("http://localhost:3100", "developer@example.com", f"LANGFUSE_LOGIN_PASSWORD in {docker.env}"):
        assert part in out
    assert "sk-lf-1" not in out and langfuse_setup.EMAIL in langfuse_setup.COMPOSE_FILE.read_text("utf-8")
    settings = Settings(_env_file=docker.env)
    assert settings.langfuse_base_url == "http://localhost:3100"
    assert settings.langfuse_public_key == "pk-lf-1" and settings.langfuse_secret_key

    assert cli.main(["langfuse"]) == 0
    assert docker.env.read_text("utf-8") == first
    assert ["--env-file", str(docker.env)] == docker.commands[2][2:4]


def test_a_quote_in_the_password_can_be_read_again(docker, monkeypatch):
    password = shlex.quote("it's $me")
    monkeypatch.setitem(globals(), "CREATED", f"LANGFUSE_LOGIN_PASSWORD={password}\n")
    assert cli.main(["langfuse"]) == 0
    assert dotenv_values(docker.env)["LANGFUSE_LOGIN_PASSWORD"] == "it's $me"


def test_a_port_that_was_changed_later_is_shown(docker, monkeypatch, capsys):
    cli.main(["langfuse"])
    assert "To send traces there" not in capsys.readouterr().out
    monkeypatch.setenv("LANGFUSE_PORT", "3200")
    assert cli.main(["langfuse"]) == 0
    out = capsys.readouterr().out
    assert "is running: http://localhost:3200" in out and "set LANGFUSE_BASE_URL=http://localhost:3200" in out


def test_a_file_with_other_keys_is_kept_and_explained(docker, capsys):
    docker.env.write_text("LANGFUSE_SECRET_KEY=sk-lf-old\n", "utf-8")
    assert cli.main(["langfuse"]) == 1
    out = capsys.readouterr().out
    assert "other keys" in out and "is running:" not in out and "sk-lf" not in out
    assert docker.env.read_text("utf-8") == "LANGFUSE_SECRET_KEY=sk-lf-old\n"


@pytest.mark.skipif(not hasattr(os, "fchown"), reason="there is no sudo on Windows")
def test_with_sudo_the_file_belongs_to_the_user(docker, monkeypatch):
    owners = []
    monkeypatch.setenv("SUDO_UID", "1000")
    monkeypatch.setenv("SUDO_GID", "1001")
    monkeypatch.setattr(langfuse_setup.os, "fchown", lambda file, *owner: owners.append(owner))
    assert cli.main(["langfuse"]) == 0 and owners == [(1000, 1001)]


@pytest.mark.skipif(not hasattr(os, "fchown"), reason="there is no sudo on Windows")
def test_a_file_that_could_not_be_written_is_not_kept(docker, monkeypatch):
    def full(*args):
        raise OSError("disk full")

    monkeypatch.setenv("SUDO_UID", "1000")
    monkeypatch.setenv("SUDO_GID", "1001")
    monkeypatch.setattr(langfuse_setup.os, "fchown", full)
    assert cli.main(["langfuse"]) == 1 and not docker.env.exists()


def test_no_docker(docker, capsys):
    docker.found = False
    assert cli.main(["langfuse"]) == 1
    assert "Docker was not found" in capsys.readouterr().out
    assert docker.commands == [] and not docker.env.exists()  # nothing to send traces to


def test_a_failed_start(docker, capsys):
    docker.code = 1
    assert cli.main(["langfuse"]) == 1
    out = capsys.readouterr().out
    assert "could not be started" in out and "old passwords" in out and "is running:" not in out and not docker.env.exists()


def test_stop(docker, capsys):
    assert cli.main(["langfuse", "--stop"]) == 0
    assert docker.commands[0][-1] == "stop" and "Its data stays" in capsys.readouterr().out
