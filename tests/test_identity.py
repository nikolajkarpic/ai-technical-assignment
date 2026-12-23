import base64
import hashlib
import hmac
import json
import logging
import time
import traceback

import jwt
import pytest
from pydantic import SecretStr

from assistant.identity import IdentityError, SecretError, check_secret, verify_identity

SECRET = SecretStr("test-secret-" + "x" * 32)
PRIVATE = "Private-Claim"  # in every rejected token, must never show up in an error or log
MISSING = object()


def claims(**changes):
    now = int(time.time())
    values = {
        "iss": "retail-web",
        "aud": "retail-agent-api",
        "sub": "diesel_manager",
        "name": PRIVATE,
        "brands": ["Diesel"],
        "iat": now,
        "exp": now + 60,
    }
    return {key: value for key, value in (values | changes).items() if value is not MISSING}


def sign(payload, secret=SECRET, algorithm="HS256"):
    return jwt.encode(payload, secret.get_secret_value(), algorithm=algorithm)


def raw_sign(payload: bytes, header=None):
    """For tokens that PyJWT refuses to create. The signature is always a correct HS256 one."""
    parts = [json.dumps(header or {"alg": "HS256", "typ": "JWT"}).encode(), payload]
    body = b".".join(base64.urlsafe_b64encode(part).rstrip(b"=") for part in parts)
    signature = hmac.new(SECRET.get_secret_value().encode(), body, hashlib.sha256).digest()
    return (body + b"." + base64.urlsafe_b64encode(signature).rstrip(b"=")).decode()


def assert_rejected(token, caplog):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(IdentityError) as caught:
        verify_identity(token, SECRET)
    error = caught.value
    assert error.__cause__ is error.__context__ is None
    logging.getLogger("test").error("rejected", exc_info=error)
    shown = "".join(traceback.format_exception(error)) + repr(error) + caplog.text
    for private in (SECRET.get_secret_value(), PRIVATE, token):
        assert not private or private not in shown


def test_valid_manager():
    scope = verify_identity(sign(claims(all_brands=False, brands=["Diesel", "Calvin Klein"])), SECRET)
    assert (scope.user_id, scope.name) == ("diesel_manager", PRIVATE)
    assert (scope.all_brands, scope.brands) == (False, ("Diesel", "Calvin Klein"))


@pytest.mark.parametrize("brands", [MISSING, []])
def test_valid_ceo(brands):
    scope = verify_identity(sign(claims(sub="ceo", all_brands=True, brands=brands)), SECRET)
    assert (scope.user_id, scope.all_brands, scope.brands) == ("ceo", True, ())


def test_small_clock_difference_is_accepted():
    now = int(time.time())
    for iat in (now + 3, now - 62):
        assert verify_identity(sign(claims(iat=iat, exp=iat + 60)), SECRET).has_access


@pytest.mark.parametrize("token", [None, "", "abc", "a.b.c", "..", "é.é.é"])
def test_missing_or_malformed_token(token, caplog):
    assert_rejected(token, caplog)


def test_changed_payload(caplog):
    header, _, signature = sign(claims()).split(".")
    _, payload, _ = sign(claims(all_brands=True, brands=MISSING)).split(".")
    assert_rejected(f"{header}.{payload}.{signature}", caplog)


@pytest.mark.parametrize(
    ("secret", "algorithm"),
    [(SecretStr("y" * 40), "HS256"), (SecretStr(""), "none"), (SecretStr("z" * 64), "HS512")],
)
def test_wrong_secret_or_algorithm(secret, algorithm, caplog):
    assert_rejected(sign(claims(), secret, algorithm), caplog)


def test_other_algorithm_with_the_right_secret(caplog):
    with pytest.warns(jwt.InsecureKeyLengthWarning):  # the secret is long enough for HS256 only
        token = sign(claims(), algorithm="HS512")
    assert_rejected(token, caplog)


@pytest.mark.parametrize("alg", ["none", "HS512", "RS256", "ES256", "hs256", None])
def test_header_cannot_choose_the_algorithm(alg, caplog):
    assert_rejected(raw_sign(json.dumps(claims()).encode(), {"alg": alg, "typ": "JWT"}), caplog)


@pytest.mark.parametrize("claim", ["iss", "aud", "sub", "name", "iat", "exp", "brands"])
def test_missing_claim(claim, caplog):
    assert_rejected(sign(claims(**{claim: MISSING})), caplog)


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "other"},
        {"aud": "other"},
        {"aud": ["retail-agent-api", "other"]},
        {"sub": ""},
        {"sub": "  "},
        {"sub": " ceo"},
        {"sub": "ceo\n"},
        {"name": " "},
        {"name": 5},
        {"brands": []},
        {"brands": "Diesel"},
        {"brands": None},
        {"brands": {"Diesel": True}},
        {"brands": ["Diesel", ""]},
        {"brands": ["Diesel", " "]},
        {"brands": ["Diesel", 1]},
        {"all_brands": True},  # together with brands
        {"all_brands": "true", "brands": MISSING},
        {"all_brands": 1, "brands": MISSING},
        {"all_brands": None},
        {"all_brands": "false"},
        {"all_brands": False, "brands": MISSING},
    ],
)
def test_wrong_claims(changes, caplog):
    assert_rejected(sign(claims(**changes)), caplog)


@pytest.mark.parametrize(("start", "end"), [(-70, -10), (0, 61), (-30, 31), (30, 60), (-3600, 30)])
def test_expired_too_long_or_in_the_future(start, end, caplog):
    now = int(time.time())
    assert_rejected(sign(claims(iat=now + start, exp=now + end)), caplog)


@pytest.mark.parametrize("value", ["Infinity", "NaN", "null", "true", '"9999999999"', "1e400"])
@pytest.mark.parametrize("claim", ["iat", "exp"])
def test_times_that_are_not_numbers(claim, value, caplog):
    payload = json.dumps(claims(**{claim: "HERE"})).replace('"HERE"', value)
    assert_rejected(raw_sign(payload.encode()), caplog)


def test_raw_sign_makes_valid_tokens():
    assert verify_identity(raw_sign(json.dumps(claims()).encode()), SECRET).has_access


@pytest.mark.parametrize("secret", [None, SecretStr(""), SecretStr("k" * 31)])
def test_missing_or_short_secret(secret):
    with pytest.raises(SecretError, match="WEB_JWT_SECRET.*openssl rand -hex 32") as caught:
        check_secret(secret)
    assert "kkk" not in str(caught.value)


def test_good_secret():
    secret = SecretStr("k" * 32)
    assert check_secret(secret) is secret
