from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass


# ---------------------------------------------------------------------------
# base64url (RFC 4648 section 5, no padding as in JWT compact serialization)
# ---------------------------------------------------------------------------

def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(s: str) -> bytes:
    if not isinstance(s, str):
        raise ValueError("b64url_decode expects a str")
    # Restore stripped padding. A length of 1 mod 4 can never be valid
    # base64, and the decoder below rejects it.
    padded = s + "=" * (-len(s) % 4)
    try:
        return base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError, UnicodeEncodeError) as exc:
        raise ValueError(f"invalid base64url input: {exc}") from exc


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


def _json_bytes(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_jwt(claims: Mapping, secret: bytes, extra_headers: Mapping | None = None) -> str:
    """Sign claims as an HS256 JWT compact serialization.

    The signature is always HMAC-SHA256 over ``b64(header).b64(payload)``.
    ``extra_headers`` may override the ``alg`` header value (e.g. to forge
    ``alg=none`` / ``alg=RS256`` tokens in tests); signing still uses
    HMAC-SHA256. Rejecting such tokens is the verifier's job, via pinning.
    """
    header: dict = {"alg": "HS256", "typ": "JWT"}
    if extra_headers:
        header.update(dict(extra_headers))
    header_b64 = b64url_encode(_json_bytes(header))
    payload_b64 = b64url_encode(_json_bytes(dict(claims)))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(secret, signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{b64url_encode(signature)}"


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

    Order matters for security:
    1. Structure (exactly 3 parts, decodable JSON objects).
    2. Algorithm pinning BEFORE the signature check -- this is what stops
       ``alg=none`` and RS256->HS256 algorithm-confusion attacks.
    3. Constant-time HMAC signature comparison.
    4. Claim checks (exp/nbf/aud/iss) only on an authenticated payload.
    """
    if not isinstance(token, str):
        raise MalformedTokenError("token must be a str")
    parts = token.split(".")
    if len(parts) != 3:
        raise MalformedTokenError(f"expected 3 parts, got {len(parts)}")
    header_b64, payload_b64, signature_b64 = parts

    try:
        header = json.loads(b64url_decode(header_b64))
    except ValueError as exc:
        raise MalformedTokenError(f"undecodable header: {exc}") from exc
    if not isinstance(header, dict):
        raise MalformedTokenError("header is not a JSON object")

    alg = header.get("alg")
    if alg not in set(algorithms):
        raise AlgorithmNotAllowedError(f"alg {alg!r} not in allowed algorithms {tuple(algorithms)!r}")

    try:
        claims = json.loads(b64url_decode(payload_b64))
    except ValueError as exc:
        raise MalformedTokenError(f"undecodable payload: {exc}") from exc
    if not isinstance(claims, dict):
        raise MalformedTokenError("payload is not a JSON object")

    try:
        signature = b64url_decode(signature_b64) if signature_b64 else b""
    except ValueError as exc:
        raise MalformedTokenError(f"undecodable signature: {exc}") from exc

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected = hmac.new(secret, signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, signature):
        raise InvalidSignatureError("signature mismatch")

    now_ts = time.time() if now is None else now

    if "exp" in claims:
        exp = claims["exp"]
        if not isinstance(exp, (int, float)) or isinstance(exp, bool):
            raise InvalidClaimError("exp claim is not a number")
        if not exp > now_ts - leeway:
            raise ExpiredTokenError("token has expired")

    if "nbf" in claims:
        nbf = claims["nbf"]
        if not isinstance(nbf, (int, float)) or isinstance(nbf, bool):
            raise InvalidClaimError("nbf claim is not a number")
        if not nbf <= now_ts + leeway:
            raise ImmatureTokenError("token is not yet valid")

    if audience is not None:
        aud = claims.get("aud")
        if isinstance(aud, str):
            ok = aud == audience
        elif isinstance(aud, (list, tuple)):
            ok = audience in aud
        else:
            ok = False
        if not ok:
            raise InvalidClaimError(f"audience {audience!r} not present in aud claim {aud!r}")

    if issuer is not None:
        if claims.get("iss") != issuer:
            raise InvalidClaimError(f"issuer {claims.get('iss')!r} != expected {issuer!r}")

    return claims


# ---------------------------------------------------------------------------
# PKCE (RFC 7636) -- Proof Key for Code Exchange
# ---------------------------------------------------------------------------

def generate_code_verifier() -> str:
    """Return a fresh code verifier: 64 chars from the unreserved set."""
    # token_urlsafe(48) yields 64 chars drawn from [A-Za-z0-9_-], a subset
    # of the RFC 7636 unreserved alphabet; slice for a fixed length.
    verifier = secrets.token_urlsafe(48)[:64]
    assert 43 <= len(verifier) <= 128
    return verifier


def code_challenge(verifier: str, method: str = "S256") -> str:
    if method == "S256":
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        return b64url_encode(digest)
    if method == "plain":
        return verifier
    raise ValueError(f"unsupported code_challenge method: {method!r}")


def verify_pkce(verifier: str, challenge: str, method: str = "S256") -> bool:
    computed = code_challenge(verifier, method)
    return hmac.compare_digest(computed, challenge)


# ---------------------------------------------------------------------------
# Mini Zanzibar (ReBAC) with snapshot history / zookies
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Tuple:
    """A relationship tuple ``object#relation@subject``.

    ``subject`` is either a plain user id (``"alice"``), a wildcard
    (``"*"``, grants any user), or a userset reference of the form
    ``"<object>#<relation>"`` (e.g. ``"group:eng#member"``), meaning
    "whoever is a member of ``group:eng``" -- resolved recursively.
    """

    object: str
    relation: str
    subject: str


class Zanzibar:
    """In-memory relationship-tuple store with versioned snapshots.

    Every write/delete bumps a global version counter. A tuple is active
    at version ``v`` iff its latest event at version ``<= v`` is a write.
    ``check(..., at_version=snapshot)`` therefore reproduces exactly the
    graph as of that snapshot (the ``zookie`` idea): later writes are
    invisible to stale readers, and later deletes do not rewrite history.
    """

    def __init__(self) -> None:
        self._version = 0
        # (version, tuple, active_after_event)
        self._events: list[tuple[int, Tuple, bool]] = []

    def write_tuple(self, obj: str, relation: str, subject: str) -> int:
        self._version += 1
        self._events.append((self._version, Tuple(obj, relation, subject), True))
        return self._version

    def delete_tuple(self, obj: str, relation: str, subject: str) -> bool:
        if not self._is_active_at(Tuple(obj, relation, subject), self._version):
            return False
        self._version += 1
        self._events.append((self._version, Tuple(obj, relation, subject), False))
        return True

    def snapshot(self) -> int:
        return self._version

    def check(self, obj: str, relation: str, subject_user: str, at_version: int | None = None) -> bool:
        version = self._version if at_version is None else at_version
        active = self._active_tuples_at(version)
        return self._check(obj, relation, subject_user, active, visited=set())

    # -- internals ---------------------------------------------------------

    def _is_active_at(self, tup: Tuple, version: int) -> bool:
        active = False
        for ver, t, is_write in self._events:
            if ver > version:
                break
            if t == tup:
                active = is_write
        return active

    def _active_tuples_at(self, version: int) -> list[Tuple]:
        state: dict[Tuple, bool] = {}
        for ver, t, is_write in self._events:
            if ver > version:
                break
            state[t] = is_write
        return [t for t, on in state.items() if on]

    def _check(self, obj: str, relation: str, user: str, active: list[Tuple], visited: set) -> bool:
        key = (obj, relation)
        if key in visited:
            return False
        visited.add(key)
        for t in active:
            if t.object != obj or t.relation != relation:
                continue
            if t.subject == user or t.subject == "*":
                return True
            if "#" in t.subject:
                sub_obj, sub_relation = t.subject.rsplit("#", 1)
                if self._check(sub_obj, sub_relation, user, active, visited):
                    return True
        return False
