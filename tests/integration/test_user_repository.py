"""Real-DB evidence for REQ-001/002/011/017/018."""
import pytest

from app.repositories.user_repository import (
    EmailAlreadyRegisteredError,
    create_user,
    get_user_by_email,
    set_user_active,
)
from app.services.auth_service import authenticate


def test_ep_create_user_then_login_succeeds(db_session):
    create_user(db_session, email="A@Test.com", password="Passw0rd1", name="Alice", role="CUSTOMER")

    found = get_user_by_email(db_session, "a@test.com")
    assert found is not None
    assert authenticate("Passw0rd1", bytes.fromhex(found.password_hash), bytes.fromhex(found.password_salt), found.is_active) is True


def test_ep_duplicate_email_is_rejected(db_session):
    create_user(db_session, email="dup@test.com", password="Passw0rd1", name="Alice", role="CUSTOMER")
    with pytest.raises(EmailAlreadyRegisteredError):
        create_user(db_session, email="dup@test.com", password="Different1", name="Bob", role="CUSTOMER")


def test_ep_deactivated_user_fails_login_check(db_session):
    user = create_user(db_session, email="b@test.com", password="Passw0rd1", name="Bob", role="PROVIDER")
    set_user_active(db_session, user.id, is_active=False)

    found = get_user_by_email(db_session, "b@test.com")
    assert authenticate("Passw0rd1", bytes.fromhex(found.password_hash), bytes.fromhex(found.password_salt), found.is_active) is False


def test_ep_set_active_on_nonexistent_user_raises(db_session):
    with pytest.raises(ValueError):
        set_user_active(db_session, 999999, is_active=False)
