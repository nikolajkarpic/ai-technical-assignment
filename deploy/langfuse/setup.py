"""Creates the passwords and keys for Docker on the first start, and never changes them afterwards.

Runs in a small container before the others, with the standard library only. See `setup` in compose.yml.
"""

import os
import secrets
import shlex
import uuid
from collections.abc import Mapping
from pathlib import Path

DEMO_PASSWORD = "retail-demo"  # in the user guide. Langfuse can only be opened on this computer

# How each value is created. The names are the same in .env.langfuse.
CREATE = {
    "LANGFUSE_PUBLIC_KEY": lambda: f"pk-lf-{uuid.uuid4()}",
    "LANGFUSE_SECRET_KEY": lambda: f"sk-lf-{uuid.uuid4()}",
    "LANGFUSE_DB_PASSWORD": lambda: secrets.token_hex(24),
    "LANGFUSE_SALT": lambda: secrets.token_hex(32),
    "LANGFUSE_ENCRYPTION_KEY": lambda: secrets.token_hex(32),  # must be 64 hexadecimal digits
}


def read(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    return dict(part.split("=", 1) for part in shlex.split(path.read_text(encoding="utf-8")))


def write(path: Path, values: Mapping[str, str]) -> None:
    """For a shell to read. All or nothing, because a half-written file would never be repaired."""
    new = path.with_suffix(".new")
    new.write_text("".join(f"{name}={shlex.quote(value)}\n" for name, value in values.items()), encoding="utf-8")
    new.chmod(0o644)  # the images use different users. Only containers that need the volume have it
    new.replace(path)


def for_services(own: Mapping[str, str]) -> dict[str, str]:
    """The same values under the names that Langfuse and its databases expect."""
    password = own["LANGFUSE_DB_PASSWORD"]
    names = ("POSTGRES_PASSWORD", "CLICKHOUSE_PASSWORD", "REDIS_AUTH", "MINIO_ROOT_PASSWORD")
    return {name: password for name in (*names, "LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY")} | {
        "DATABASE_URL": f"postgresql://postgres:{password}@postgres:5432/postgres",
        "SALT": own["LANGFUSE_SALT"],
        "NEXTAUTH_SECRET": own["LANGFUSE_SALT"],
        "ENCRYPTION_KEY": own["LANGFUSE_ENCRYPTION_KEY"],
        "LANGFUSE_INIT_PROJECT_PUBLIC_KEY": own["LANGFUSE_PUBLIC_KEY"],
        "LANGFUSE_INIT_PROJECT_SECRET_KEY": own["LANGFUSE_SECRET_KEY"],
        "LANGFUSE_INIT_USER_PASSWORD": own["LANGFUSE_LOGIN_PASSWORD"],
    }


def main(folder: Path, given: Mapping[str, str]) -> None:
    """`given`: the environment, with the values of an older .env.langfuse, if there is one."""
    langfuse, app = folder / "langfuse" / "langfuse.env", folder / "app" / "app.env"
    stored = read(langfuse)
    own = {name: stored.get(name) or given.get(name) or create() for name, create in CREATE.items()}
    login = "LANGFUSE_LOGIN_PASSWORD"
    chosen = (stored.get(login), given.get(login), given.get("CHOSEN_LOGIN_PASSWORD"))
    # Langfuse never starts with fewer than 8 characters. An error here would stop the chat too, without a visible reason.
    own[login] = next((password for password in chosen if password and len(password) >= 8), DEMO_PASSWORD)
    write(langfuse, own)
    write(langfuse.with_name("services.env"), for_services(own))
    keys = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")
    write(folder / "keys" / "keys.env", {name: own[name] for name in keys})
    if not read(app):
        write(app, {"WEB_JWT_SECRET": secrets.token_hex(32)})


if __name__ == "__main__":
    main(Path("/secrets"), os.environ)
