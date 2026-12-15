from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


# ---------------------------------------------------------------------------
# base64url (RFC 4648 section 5, no padding as in JWT compact serialization)
# ---------------------------------------------------------------------------

def b64url_encode(data: bytes) -> str:
    raise NotImplementedError("TODO: implement b64url_encode")


def b64url_decode(s: str) -> bytes:
    raise NotImplementedError("TODO: implement b64url_decode")


# ---------------------------------------------------------------------------
# JWT (HS256 only) -- RFC 7519
# ---------------------------------------------------------------------------

class JWTError(Exception):
    """Base class for all JWT verification failures."""


class MalformedTokenError(JWTError):
    pass


class AlgorithmNotAllowedError(JWTError):
    pass


class InvalidSignatureError(JWTError):
    pass


class ExpiredTokenError(JWTError):
    pass


class ImmatureTokenError(JWTError):
    pass


class InvalidClaimError(JWTError):
    pass


def sign_jwt(claims: Mapping, secret: bytes, extra_headers: Mapping | None = None) -> str:
    """Sign claims as an HS256 JWT compact serialization.

    The signature is always HMAC-SHA256 over ``b64(header).b64(payload)``.
    ``extra_headers`` may override the ``alg`` header value (e.g. to forge
    ``alg=none`` / ``alg=RS256`` tokens in tests).
    """
    raise NotImplementedError("TODO: implement sign_jwt")


def verify_jwt(
    token: str,
    secret: bytes,
    *,
    algorithms: Iterable[str] = ("HS256",),
    audience: str | None = None,
    issuer: str | None = None,
    now: float | None = None,
    leeway: float = 0,
) -> dict:
    """Verify an HS256 JWT and return its claims.

    Pin the allowed algorithms BEFORE checking the signature, compare the
    signature in constant time, then check exp/nbf/aud/iss claims.
    """
    raise NotImplementedError("TODO: implement verify_jwt")


# ---------------------------------------------------------------------------
# PKCE (RFC 7636) -- Proof Key for Code Exchange
# ---------------------------------------------------------------------------

def generate_code_verifier() -> str:
    raise NotImplementedError("TODO: implement generate_code_verifier")


def code_challenge(verifier: str, method: str = "S256") -> str:
    raise NotImplementedError("TODO: implement code_challenge")


def verify_pkce(verifier: str, challenge: str, method: str = "S256") -> bool:
    raise NotImplementedError("TODO: implement verify_pkce")


# ---------------------------------------------------------------------------
# Mini Zanzibar (ReBAC) with snapshot history / zookies
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Tuple:
    """A relationship tuple ``object#relation@subject``.

    ``subject`` is a plain user id, a wildcard ``"*"``, or a userset
    reference ``"<object>#<relation>"`` (e.g. ``"group:eng#member"``)
    resolved recursively during ``check``.
    """

    object: str
    relation: str
    subject: str


class Zanzibar:
    """In-memory relationship-tuple store with versioned snapshots."""

    def __init__(self) -> None:
        raise NotImplementedError("TODO: implement Zanzibar.__init__")

    def write_tuple(self, obj: str, relation: str, subject: str) -> int:
        raise NotImplementedError("TODO: implement write_tuple")

    def delete_tuple(self, obj: str, relation: str, subject: str) -> bool:
        raise NotImplementedError("TODO: implement delete_tuple")

    def snapshot(self) -> int:
        raise NotImplementedError("TODO: implement snapshot")

    def check(self, obj: str, relation: str, subject_user: str, at_version: int | None = None) -> bool:
        raise NotImplementedError("TODO: implement check")
