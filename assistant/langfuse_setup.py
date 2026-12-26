"""`python -m assistant langfuse`: starts Langfuse on this computer with Docker."""

import os
import shlex
import shutil
import subprocess

from dotenv import dotenv_values
from rich.console import Console

from assistant.config import ROOT

ENV_FILE = ROOT / ".env.langfuse"  # `Settings` reads it
COMPOSE_FILE = ROOT / "deploy" / "langfuse" / "compose.yml"
EMAIL = "developer@example.com"  # as in the Compose file


def _save_env() -> bool:
    """Copies the secrets that Docker created, so that the assistant can use them outside Docker. Only this user can read
    the file. An existing file is never changed. False if its key is another one: Docker keeps what it had first."""
    command = [*_command(), "exec", "-T", "web", "cat", "/secrets/langfuse.env"]
    found = subprocess.run(command, stdout=subprocess.PIPE, check=True, text=True, env=_environment()).stdout
    if ENV_FILE.exists():
        created = dict(part.split("=", 1) for part in shlex.split(found))
        return dotenv_values(ENV_FILE).get("LANGFUSE_SECRET_KEY") == created.get("LANGFUSE_SECRET_KEY")
    descriptor = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with open(descriptor, "w", encoding="utf-8") as file:
            if "SUDO_UID" in os.environ:  # Docker often needs sudo, but the assistant must read this file without it
                os.fchown(descriptor, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
            # The shell and .env files write a ' inside quotes in different ways. Docker could not read the file again.
            file.write(f"LANGFUSE_BASE_URL={_address()}\n" + found.replace("""'"'"'""", r"\'"))
    except BaseException:  # a half-written file would never be repaired
        ENV_FILE.unlink(missing_ok=True)
        raise
    return True


def _address() -> str:
    """With the port that Docker uses. The order is that of `_command`: the last file wins."""
    name = "LANGFUSE_PORT"
    port = os.environ.get(name) or (dotenv_values(ROOT / ".env") | dotenv_values(ENV_FILE)).get(name)
    return f"http://localhost:{port or 3100}"


def _command() -> list[str]:
    files = [part for path in (ROOT / ".env", ENV_FILE) if path.exists() for part in ("--env-file", str(path))]
    return ["docker", "compose", *files, "-f", str(COMPOSE_FILE)]


def _environment() -> dict[str, str]:
    """The web chat belongs to the same project. Docker would otherwise warn that this file does not name it."""
    return os.environ | {"COMPOSE_IGNORE_ORPHANS": "true"}


def _compose(*args: str) -> bool:
    """Docker shows its own progress and errors on the screen."""
    return subprocess.run([*_command(), *args], env=_environment()).returncode == 0


def _has_docker(console: Console) -> bool:
    if shutil.which("docker"):
        return True
    console.print("Docker was not found. Install it first: https://docs.docker.com/get-docker/")
    console.print("The assistant also works without Langfuse.")
    return False


def start(console: Console) -> int:
    if not _has_docker(console):
        return 1
    console.print("Starting Langfuse. The first time takes several minutes.")
    if not _compose("up", "-d", "--wait"):
        console.print("Langfuse could not be started. Check that Docker is running, and Docker's messages above.")
        console.print('If Langfuse ran here before, its old data needs the old passwords. See "Common problems" in the guide.')
        return 1
    try:
        same = _save_env()
    except (OSError, subprocess.CalledProcessError) as error:
        console.print(f"Langfuse runs, but its keys could not be saved in {ENV_FILE} ({type(error).__name__}).")
        return 1
    if not same:
        console.print(f"Langfuse runs, but with other keys than those in {ENV_FILE}, so it would refuse the traces.")
        console.print("Rename that file and run this command again. It then saves the right keys.")
        return 1
    console.print(f"Langfuse is running: {_address()}")
    if dotenv_values(ENV_FILE).get("LANGFUSE_BASE_URL") != _address():  # the port was changed later
        console.print(f"To send traces there, set LANGFUSE_BASE_URL={_address()} in {ENV_FILE}")
    console.print(f"Email: {EMAIL}")
    console.print(f"Password: LANGFUSE_LOGIN_PASSWORD in {ENV_FILE}")
    console.print("Restart the assistant if it is running. It then sends its traces there.")
    return 0


def stop(console: Console) -> int:
    if not _has_docker(console):
        return 1
    if not _compose("stop"):
        console.print("Langfuse could not be stopped. See Docker's messages above.")
        return 1
    console.print("Langfuse is stopped. Its data stays.")
    return 0
