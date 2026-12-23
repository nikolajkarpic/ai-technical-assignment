"""`python -m assistant langfuse`: starts Langfuse on this computer with Docker."""

import os
import secrets
import shutil
import subprocess
import uuid

from dotenv import dotenv_values
from rich.console import Console

from assistant.config import ROOT

ENV_FILE = ROOT / ".env.langfuse"  # `Settings` reads it too
COMPOSE_FILE = ROOT / "deploy" / "langfuse" / "compose.yml"
EMAIL = "developer@example.com"  # as in the Compose file


def _create_env() -> bool:
    """Random passwords and keys, only readable by this user. False if the file exists: it is never changed."""
    values = {
        "LANGFUSE_BASE_URL": "http://localhost:3100",
        "LANGFUSE_PUBLIC_KEY": f"pk-lf-{uuid.uuid4()}",
        "LANGFUSE_SECRET_KEY": f"sk-lf-{uuid.uuid4()}",
        "LANGFUSE_LOGIN_PASSWORD": secrets.token_hex(12),
        "LANGFUSE_DB_PASSWORD": secrets.token_hex(24),
        "LANGFUSE_SALT": secrets.token_hex(32),
        "LANGFUSE_ENCRYPTION_KEY": secrets.token_hex(32),  # must be 64 hexadecimal digits
    }
    try:
        descriptor = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    try:
        with open(descriptor, "w", encoding="utf-8") as file:
            if "SUDO_UID" in os.environ:  # Docker often needs sudo, but the assistant must read this file without it
                os.fchown(descriptor, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
            file.writelines(f"{name}={value}\n" for name, value in values.items())
    except BaseException:  # a half-written file would never be repaired
        ENV_FILE.unlink(missing_ok=True)
        raise
    return True


def _compose(*args: str) -> bool:
    """Docker shows its own progress and errors on the screen."""
    command = ["docker", "compose", "--env-file", str(ENV_FILE), "-f", str(COMPOSE_FILE), *args]
    return subprocess.run(command).returncode == 0


def _has_docker(console: Console) -> bool:
    if shutil.which("docker"):
        return True
    console.print("Docker was not found. Install it first: https://docs.docker.com/get-docker/")
    console.print("The assistant also works without Langfuse.")
    return False


def start(console: Console) -> int:
    if not _has_docker(console):
        return 1
    try:
        created = _create_env()
    except OSError as error:
        console.print(f"{ENV_FILE} could not be written ({type(error).__name__}).")
        return 1
    console.print("Starting Langfuse. The first time takes several minutes.")
    if not _compose("up", "-d", "--wait"):
        console.print("Langfuse could not be started. Check that Docker is running, and Docker's messages above.")
        if created:
            console.print("If Langfuse ran here before, its old data needs the old passwords in .env.langfuse.")
        return 1
    console.print(f"Langfuse is running: {dotenv_values(ENV_FILE).get('LANGFUSE_BASE_URL')}")
    console.print(f"Email: {EMAIL}")
    console.print(f"Password: LANGFUSE_LOGIN_PASSWORD in {ENV_FILE}")
    console.print("Restart the assistant if it is running. It then sends its traces there.")
    return 0


def stop(console: Console) -> int:
    if not ENV_FILE.exists():
        console.print("Langfuse is not set up here, so there is nothing to stop.")
        return 0
    if not _has_docker(console):
        return 1
    if not _compose("stop"):
        console.print("Langfuse could not be stopped. See Docker's messages above.")
        return 1
    console.print("Langfuse is stopped. Its data stays.")
    return 0
