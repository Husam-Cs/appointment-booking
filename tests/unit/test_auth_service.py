"""EP/BVA tests for REQ-001 (password policy) and REQ-011 (email uniqueness)."""
import pytest

from app.services.auth_service import (
    authenticate,
    hash_password,
    is_email_available,
    is_strong_password,
    verify_password,
)


# --- EP/BVA: password length boundary (>=8) ---

def test_bva_password_length_7_rejected():
    assert is_strong_password("Abcdef1") is False  # 7 chars


def test_bva_password_length_8_accepted():
    assert is_strong_password("Abcdefg1") is True  # 8 chars, has letter+digit


def test_ep_password_missing_digit_rejected():
    assert is_strong_password("Abcdefgh") is False


def test_ep_password_missing_letter_rejected():
    assert is_strong_password("12345678") is False


def test_ep_password_valid_long_password_accepted():
    assert is_strong_password("ValidPass123") is True


# --- EP: email uniqueness ---

def test_ep_email_available_when_not_in_use():
    assert is_email_available("new@example.com", {"a@example.com", "b@example.com"}) is True


def test_ep_email_unavailable_when_already_used():
    assert is_email_available("a@example.com", {"a@example.com", "b@example.com"}) is False


def test_ep_email_comparison_is_case_insensitive():
    assert is_email_available("A@Example.com", {"a@example.com"}) is False


# --- hashing round-trip ---

def test_hash_and_verify_round_trip_succeeds():
    digest, salt = hash_password("MyPassw0rd")
    assert verify_password("MyPassw0rd", digest, salt) is True


def test_verify_fails_for_wrong_password():
    digest, salt = hash_password("MyPassw0rd")
    assert verify_password("WrongPassword1", digest, salt) is False


# --- REQ-002: login ---

def test_ep_active_account_correct_password_logs_in():
    digest, salt = hash_password("MyPassw0rd")
    assert authenticate("MyPassw0rd", digest, salt, is_active=True) is True


def test_ep_active_account_wrong_password_fails():
    digest, salt = hash_password("MyPassw0rd")
    assert authenticate("WrongPassword1", digest, salt, is_active=True) is False


def test_ep_deactivated_account_fails_even_with_correct_password():
    """BR-010: a deactivated account can't log in regardless of password."""
    digest, salt = hash_password("MyPassw0rd")
    assert authenticate("MyPassw0rd", digest, salt, is_active=False) is False
