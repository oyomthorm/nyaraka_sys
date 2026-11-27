"""Argon2id password hashing wrapper."""
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Return an argon2id hash of the password."""
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Return True iff password matches the stored hash.

    Never raises: malformed hashes and mismatches both return False.
    """
    try:
        _hasher.verify(password_hash, password)
        return True
    except VerificationError:
        return False
