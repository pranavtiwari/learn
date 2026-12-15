"""Lesson 08-01: Hashing, HMAC, Constant-Time Comparison & Password KDFs.

NOTE: Implement these primitives directly from `hashlib` and `secrets`
(do NOT call `hmac.new` or `hmac.compare_digest`).
"""

from __future__ import annotations

from typing import Any


def constant_time_compare(a: bytes, b: bytes) -> bool:
    """Compare two byte strings without short-circuiting on content."""
    raise NotImplementedError("TODO: implement constant_time_compare")


def hmac_sha256(key: bytes, message: bytes) -> bytes:
    """Compute RFC 2104 HMAC-SHA256 using hashlib.sha256."""
    raise NotImplementedError("TODO: implement hmac_sha256")


def hash_password(
    password: str,
    iterations: int = 100_000,
    salt: bytes | None = None,
) -> str:
    """Return 'pbkdf2_sha256$<iterations>$<salt_hex>$<dk_hex>'."""
    raise NotImplementedError("TODO: implement hash_password")


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored PBKDF2 hash string."""
    raise NotImplementedError("TODO: implement verify_password")


def sign_token(
    payload: dict[str, Any],
    secret: bytes,
    ttl_seconds: int = 3600,
    now: int | None = None,
) -> str:
    """Create a base64url-encoded, HMAC-SHA256 signed token with an 'exp' claim."""
    raise NotImplementedError("TODO: implement sign_token")


def verify_token(
    token: str,
    secret: bytes,
    now: int | None = None,
) -> dict[str, Any] | None:
    """Verify token signature and expiration. Return payload dict or None."""
    raise NotImplementedError("TODO: implement verify_token")
