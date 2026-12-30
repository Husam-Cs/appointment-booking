"""EP/BVA tests for the JWT encode/decode helpers."""
import time

import jwt as pyjwt
import pytest

from app.auth.jwt import (
    ALGORITHM,
    JWT_SECRET,
    InvalidTokenError,
    create_access_token,
    decode_access_token,
)


def test_ep_valid_token_decodes_to_same_user_and_role():
    token = create_access_token(42, "PROVIDER")
    payload = decode_access_token(token)
    assert payload == {"user_id": 42, "role": "PROVIDER"}


def test_ep_tampered_signature_is_rejected():
    token = create_access_token(1, "CUSTOMER")
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    with pytest.raises(InvalidTokenError):
        decode_access_token(tampered)


def test_bva_expired_token_is_rejected():
    expired_payload = {
        "sub": "1",
        "role": "CUSTOMER",
        "iat": int(time.time()) - 7200,
        "exp": int(time.time()) - 1,
    }
    expired_token = pyjwt.encode(expired_payload, JWT_SECRET, algorithm=ALGORITHM)
    with pytest.raises(InvalidTokenError):
        decode_access_token(expired_token)


def test_ep_malformed_token_is_rejected():
    with pytest.raises(InvalidTokenError):
        decode_access_token("not-a-real-token")
