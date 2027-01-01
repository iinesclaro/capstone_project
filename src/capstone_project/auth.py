"""Email/password authentication for Voyager AI.

Uses the existing users collection and DocStore interface. Passwords are stored
as salted scrypt hashes; plaintext passwords are never persisted.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from typing import Any

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_HASH_BYTES = 64


def normalise_email(email: str) -> str:
    """Validate and canonicalise an email address."""
    value = email.strip().casefold()
    if len(value) > 254 or not _EMAIL.fullmatch(value):
        raise ValueError("Enter a valid email address.")
    return value


def validate_password(password: str) -> None:
    if len(password) < 8:
        raise ValueError("Your password must contain at least 8 characters.")
    if len(password) > 128:
        raise ValueError("Your password must contain no more than 128 characters.")


def hash_password(password: str) -> str:
    """Create a salted scrypt hash. The original password is never persisted."""
    validate_password(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_HASH_BYTES,
    )
    parts = (
        str(_SCRYPT_N),
        str(_SCRYPT_R),
        str(_SCRYPT_P),
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )
    return "scrypt$" + "$".join(parts)


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a password using a constant-time digest comparison."""
    try:
        scheme, n, r, p, salt_text, digest_text = encoded_hash.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (AttributeError, TypeError, ValueError, UnicodeError):
        return False


def ensure_email_index(store: Any) -> None:
    """Create a unique email index in MongoDB; JSON test storage needs no index."""
    db = getattr(store, "db", None)
    if db is not None:
        db["users"].create_index(
            [("email", 1)],
            unique=True,
            partialFilterExpression={"email": {"$type": "string"}},
            name="unique_account_email",
        )


def register_account(
    store: Any,
    email: str,
    password: str,
    existing_user_id: str | None = None,
) -> str:
    """Create an account or attach an existing anonymous user ID.

    Attaching the old ID preserves trips already stored under that ID. It is
    intended as a migration convenience for this project; possession of an
    old ID alone is not strong identity verification for a public production app.
    """
    email = normalise_email(email)
    validate_password(password)
    ensure_email_index(store)

    if store.find("users", {"email": email}):
        raise ValueError("An account with this email already exists.")

    password_hash = hash_password(password)

    if existing_user_id and existing_user_id.strip():
        existing_user_id = existing_user_id.strip()
        matches = store.find("users", {"user_id": existing_user_id})
        if not matches:
            raise ValueError("That existing Traveller ID was not found.")
        account = matches[0]
        if account.get("password_hash"):
            raise ValueError("That Traveller ID is already linked to an account.")
        try:
            updated = store.update(
                "users",
                account["id"],
                {"email": email, "password_hash": password_hash},
            )
        except Exception as exc:
            if "duplicate" in str(exc).lower():
                raise ValueError("An account with this email already exists.") from exc
            raise
        if updated is None:
            raise ValueError("The account could not be created. Please try again.")
        return existing_user_id

    user_id = f"user-{uuid.uuid4().hex}"
    try:
        store.insert(
            "users",
            {
                "user_id": user_id,
                "email": email,
                "password_hash": password_hash,
            },
        )
    except Exception as exc:
        if "duplicate" in str(exc).lower():
            raise ValueError("An account with this email already exists.") from exc
        raise
    return user_id


def authenticate(store: Any, email: str, password: str) -> tuple[str, str]:
    """Return (user_id, canonical_email) after validating credentials."""
    email = normalise_email(email)
    ensure_email_index(store)
    matches = store.find("users", {"email": email})
    if not matches or not matches[0].get("password_hash"):
        raise ValueError("Email or password is incorrect.")

    account = matches[0]
    if not verify_password(password, account["password_hash"]):
        raise ValueError("Email or password is incorrect.")

    return account["user_id"], email


def is_account_user(store: Any, user_id: str) -> bool:
    """Whether this user ID has been linked to an email/password account."""
    matches = store.find("users", {"user_id": user_id})
    return bool(matches and matches[0].get("password_hash"))
