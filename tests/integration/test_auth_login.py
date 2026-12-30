"""Real-DB evidence for REQ-002 login (app.auth.service.login)."""
import pytest

from app.auth.jwt import decode_access_token
from app.auth.service import InvalidCredentialsError, login
from app.repositories.user_repository import create_user, set_user_active


def test_ep_correct_credentials_returns_a_valid_token(db_session):
    user = create_user(db_session, email="a@test.com", password="Passw0rd1", name="A", role="CUSTOMER")
    token = login(db_session, "a@test.com", "Passw0rd1")
    payload = decode_access_token(token)
    assert payload == {"user_id": user.id, "role": "CUSTOMER"}


def test_ep_wrong_password_is_rejected(db_session):
    create_user(db_session, email="a@test.com", password="Passw0rd1", name="A", role="CUSTOMER")
    with pytest.raises(InvalidCredentialsError):
        login(db_session, "a@test.com", "WrongPassword1")


def test_ep_unknown_email_is_rejected(db_session):
    with pytest.raises(InvalidCredentialsError):
        login(db_session, "nobody@test.com", "Passw0rd1")


def test_ep_deactivated_account_is_rejected_even_with_correct_password(db_session):
    user = create_user(db_session, email="a@test.com", password="Passw0rd1", name="A", role="CUSTOMER")
    set_user_active(db_session, user.id, is_active=False)
    with pytest.raises(InvalidCredentialsError):
        login(db_session, "a@test.com", "Passw0rd1")
