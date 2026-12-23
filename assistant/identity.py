"""Checks the signed demo identity from the web server. This side can only verify, never issue one."""

from typing import Annotated

import jwt
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from assistant.models import Scope

ISSUER = "retail-web"
AUDIENCE = "retail-agent-api"
MAX_LIFETIME_S = 60
CLOCK_TOLERANCE_S = 5  # the two servers' clocks may differ by this much, for both iat and exp
MIN_SECRET_CHARS = 32


class IdentityError(Exception):
    """The token does not prove who the user is. Holds no reason and nothing from the token."""

    def __init__(self) -> None:
        super().__init__("The identity token is missing or not valid.")


class SecretError(Exception):
    """WEB_JWT_SECRET is missing or too short."""


NotBlank = Annotated[str, Field(pattern=r"\S")]  # unlike NonEmptyStr, this does not strip


class _Claims(BaseModel):
    model_config = ConfigDict(strict=True)

    sub: NotBlank
    name: NotBlank
    all_brands: bool = False
    brands: list[NotBlank] = []
    iat: int
    exp: int


def check_secret(secret: SecretStr | None) -> SecretStr:
    """Return the secret if it is usable. Call this once at startup."""
    if secret is None or len(secret.get_secret_value()) < MIN_SECRET_CHARS:
        raise SecretError(
            f"WEB_JWT_SECRET is missing or shorter than {MIN_SECRET_CHARS} characters. "
            "Create one with `openssl rand -hex 32` and put it in .env."
        )
    return secret


def _read_scope(token: str | None, secret: SecretStr) -> Scope | None:
    payload = jwt.decode(
        token,
        secret.get_secret_value(),
        algorithms=["HS256"],
        issuer=ISSUER,
        audience=AUDIENCE,
        leeway=CLOCK_TOLERANCE_S,
        options={"require": ["iss", "aud", "sub", "name", "iat", "exp"], "strict_aud": True},
    )
    claims = _Claims.model_validate(payload)
    if claims.exp - claims.iat > MAX_LIFETIME_S:
        return None
    scope = Scope(
        user_id=claims.sub, name=claims.name, all_brands=claims.all_brands, brands=tuple(claims.brands)
    )
    # Scope strips its user_id, so " ceo" must not come out as "ceo".
    return scope if scope.has_access and scope.user_id == claims.sub else None


def verify_identity(token: str | None, secret: SecretStr) -> Scope:
    """Turn a signed token into the user's scope. Raises IdentityError for anything wrong with it."""
    try:
        scope = _read_scope(token, secret)
    except Exception:  # untrusted input: whatever fails here means no access
        scope = None
    if scope is None:
        # Raised outside the except block, so the original error and its claims are not attached.
        raise IdentityError
    return scope
