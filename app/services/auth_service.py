"""Registration validation (REQ-001/REQ-011) and password handling.

Password hashing uses stdlib pbkdf2 (zero extra dependency) for this
Phase 2 slice; swapping to passlib/bcrypt later is a one-function change.
"""
import hashlib
import os

MIN_PASSWORD_LENGTH = 8


def is_strong_password(password: str) -> bool:
    """EP: valid if length >= 8 and contains at least one digit and one
    letter. Invalid otherwise."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return False
    has_letter = any(c.isalpha() for c in password)
    has_digit = any(c.isdigit() for c in password)
    return has_letter and has_digit


def is_email_available(email: str, existing_emails: set[str]) -> bool:
    """BR-010-adjacent: registration requires a not-already-registered
    email (case-insensitive)."""
    return email.strip().lower() not in {e.strip().lower() for e in existing_emails}


def hash_password(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
    return digest, salt


def verify_password(password: str, digest: bytes, salt: bytes) -> bool:
    candidate, _ = hash_password(password, salt)
    return candidate == digest


def authenticate(password: str, digest: bytes, salt: bytes, is_active: bool) -> bool:
    """REQ-002 login: wrong password always fails; a deactivated account
    (BR-010) fails login even with the correct password."""
    if not is_active:
        return False
    return verify_password(password, digest, salt)
