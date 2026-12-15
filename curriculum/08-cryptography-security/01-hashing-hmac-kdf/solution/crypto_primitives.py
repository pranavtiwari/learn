"""Lesson 08-01 Reference Solution: Hashing, HMAC, Constant-Time & KDFs."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from typing import Any

_SHA256_BLOCK_SIZE = 64


def constant_time_compare(a: bytes, b: bytes) -> bool:
    if len(a) != len(b):
        return False
    diff = 0
    for x, y in zip(a, b):
        diff |= x ^ y
    return diff == 0


def hmac_sha256(key: bytes, message: bytes) -> bytes:
    if len(key) > _SHA256_BLOCK_SIZE:
        key = hashlib.sha256(key).digest()
    key = key.ljust(_SHA256_BLOCK_SIZE, b"\x00")

    ipad = bytes(b ^ 0x36 for b in key)
    opad = bytes(b ^ 0x5C for b in key)

    inner = hashlib.sha256(ipad + message).digest()
    return hashlib.sha256(opad + inner).digest()


def hash_password(
    password: str,
    iterations: int = 100_000,
    salt: bytes | None = None,
) -> str:
    if iterations < 1:
        raise ValueError("iterations must be >= 1")
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        iterations,
        dklen=32,
    )
    return f"pbkdf2_sha256${iterations}${salt_bytes.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split("$")
    if len(parts) != 4:
        return False
    algo, iter_str, salt_hex, dk_hex = parts
    if algo != "pbkdf2_sha256":
        return False
    try:
        iterations = int(iter_str)
        if iterations < 1:
            return False
        salt_bytes = bytes.fromhex(salt_hex)
        expected_dk = bytes.fromhex(dk_hex)
    except ValueError:
        return False

    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        iterations,
        dklen=len(expected_dk),
    )
    return constant_time_compare(derived, expected_dk)


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text.encode("ascii") + pad.encode("ascii"))


def sign_token(
    payload: dict[str, Any],
    secret: bytes,
    ttl_seconds: int = 3600,
    now: int | None = None,
) -> str:
    now_ts = int(time.time()) if now is None else now
    claims = dict(payload)
    claims["exp"] = now_ts + ttl_seconds
    raw_json = json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64_payload = _b64u_encode(raw_json)
    sig = hmac_sha256(secret, b64_payload.encode("ascii"))
    return f"{b64_payload}.{_b64u_encode(sig)}"


def verify_token(
    token: str,
    secret: bytes,
    now: int | None = None,
) -> dict[str, Any] | None:
    if not isinstance(token, str) or token.count(".") != 1:
        return None
    b64_payload, b64_sig = token.split(".", 1)
    try:
        actual_sig = _b64u_decode(b64_sig)
        raw_json = _b64u_decode(b64_payload)
    except Exception:
        return None

    expected_sig = hmac_sha256(secret, b64_payload.encode("ascii"))
    if not constant_time_compare(actual_sig, expected_sig):
        return None

    try:
        claims = json.loads(raw_json.decode("utf-8"))
    except Exception:
        return None

    if not isinstance(claims, dict):
        return None
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool):
        return None

    now_ts = int(time.time()) if now is None else now
    if exp <= now_ts:
        return None
    return claims
