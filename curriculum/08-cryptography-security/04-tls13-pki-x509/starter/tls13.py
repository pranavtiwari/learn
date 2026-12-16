"""Lesson 08-04: TLS 1.3 key schedule, handshake simulation & PKI chains.

Implements the RFC 8446 3-stage HKDF key schedule (early -> handshake ->
master), transcript-bound Finished MACs, and asymmetric PKI chain
verification using deterministic Schnorr signatures over RFC 3526 Group 14
(2048-bit MODP).  The shared secret passed to the handshake functions is
injected and stands in for the secret that a real (EC)DHE key exchange
would derive.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Sequence

# RFC 3526 Group 14 (2048-bit MODP safe prime p = 2q + 1, generator g = 2)
DH_P = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1"
    "29024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245"
    "E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D"
    "C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D"
    "670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9"
    "DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AACAA68FFFFFFFFFFFFFFFF",
    16,
)
DH_Q = (DH_P - 1) // 2
DH_G = 2


def hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    """PRK = HMAC-SHA256(salt, IKM); an empty salt means 32 zero bytes."""
    raise NotImplementedError("TODO: implement hkdf_extract")


def hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    """Standard HKDF-Expand: T(i) = HMAC(PRK, T(i-1) || info || byte(i)); 0 <= length <= 8160."""
    raise NotImplementedError("TODO: implement hkdf_expand")


def hkdf_expand_label(secret: bytes, label: str, context: bytes, length: int) -> bytes:
    """RFC 8446 HKDF-Expand-Label: u16 length || u8 len || b"tls13 "+label || u8 len || context."""
    raise NotImplementedError("TODO: implement hkdf_expand_label")


def derive_secret(secret: bytes, label: str, transcript_hash: bytes) -> bytes:
    """Derive a 32-byte TLS 1.3 secret bound to the transcript hash."""
    raise NotImplementedError("TODO: implement derive_secret")


def traffic_secrets(shared_secret: bytes, transcript_hash: bytes) -> tuple[bytes, bytes]:
    """Handshake traffic secrets via RFC 8446 early -> derived1 -> handshake_secret."""
    raise NotImplementedError("TODO: implement traffic_secrets")


def application_traffic_secrets(shared_secret: bytes, transcript_hash: bytes) -> tuple[bytes, bytes]:
    """Application traffic secrets via RFC 8446 handshake_secret -> derived2 -> master_secret."""
    raise NotImplementedError("TODO: implement application_traffic_secrets")


def key_iv(traffic_secret: bytes) -> tuple[bytes, bytes]:
    """Per-direction traffic key (16 bytes) and IV (12 bytes), empty context."""
    raise NotImplementedError("TODO: implement key_iv")


def finished_mac(traffic_secret: bytes, transcript_hash: bytes) -> bytes:
    """Finished MAC: HMAC-SHA256(finished_key, transcript_hash)."""
    raise NotImplementedError("TODO: implement finished_mac")


def verify_finished(traffic_secret: bytes, transcript_hash: bytes, mac: bytes) -> bool:
    """Constant-time check of a Finished MAC under the given traffic secret."""
    raise NotImplementedError("TODO: implement verify_finished")


def derive_public_key(secret: bytes) -> bytes:
    """Derive the 256-byte Group 14 Schnorr public key g^x mod p from ``secret``."""
    raise NotImplementedError("TODO: implement derive_public_key")


def schnorr_sign(secret: bytes, msg: bytes) -> bytes:
    """Create a deterministic 512-byte Schnorr signature (R || s) over ``msg``."""
    raise NotImplementedError("TODO: implement schnorr_sign")


def schnorr_verify(public_key: bytes, msg: bytes, sig: bytes) -> bool:
    """Verify a Schnorr signature (R || s) against ``public_key`` and ``msg``."""
    raise NotImplementedError("TODO: implement schnorr_verify")


@dataclass(frozen=True)
class Certificate:
    """An X.509-style certificate. ``signature`` is Schnorr(issuer_secret, body)."""

    subject: str
    issuer: str
    san_dns: tuple[str, ...]
    not_before: int
    not_after: int
    serial: int
    is_ca: bool
    key_usage: frozenset[str]
    public_key: bytes = b""
    signature: bytes = b""


def certificate_body(cert: Certificate) -> bytes:
    """Deterministic canonical encoding of every field except ``signature``."""
    raise NotImplementedError("TODO: implement certificate_body")


def issue_certificate(
    subject: str,
    issuer: str,
    san_dns: Sequence[str],
    not_before: int,
    not_after: int,
    serial: int,
    is_ca: bool,
    key_usage: Sequence[str] | set[str] | frozenset[str],
    issuer_secret: bytes,
    public_key: bytes = b"",
) -> Certificate:
    """Issue a certificate signed (Schnorr) by ``issuer_secret``."""
    raise NotImplementedError("TODO: implement issue_certificate")


@dataclass(frozen=True)
class ChainResult:
    ok: bool
    errors: tuple[str, ...]


def verify_chain(
    leaf: Certificate,
    intermediates: Sequence[Certificate],
    trust_roots: Mapping[str, bytes],
    hostname: str,
    now: int,
    required_usage: str = "server_auth",
) -> ChainResult:
    """Verify leaf -> ... -> trusted root, validity, usage and hostname.

    ``trust_roots`` maps trusted CA subjects to their public keys.
    """
    raise NotImplementedError("TODO: implement verify_chain")


@dataclass(frozen=True)
class HandshakeResult:
    transcript_hash: bytes
    client_traffic: bytes
    server_traffic: bytes
    client_key: bytes
    client_iv: bytes
    server_finished: bytes
    verified: bool


def encode_client_hello(random32: bytes) -> bytes:
    """ClientHello: version (0x0304) || random || count2 || [0x1301, 0x1302].

    Note: RFC 8446 sends legacy_version 0x0303 on the wire and puts 0x0304 in
    the supported_versions extension; this simplified framing encodes 0x0304 directly.
    """
    raise NotImplementedError("TODO: implement encode_client_hello")


def encode_server_hello(random32: bytes, cipher: int) -> bytes:
    """ServerHello: version (0x0304) || random || chosen cipher.

    Note: RFC 8446 sends legacy_version 0x0303 on the wire and puts 0x0304 in
    the supported_versions extension; this simplified framing encodes 0x0304 directly.
    """
    raise NotImplementedError("TODO: implement encode_server_hello")


def simulate_handshake(
    client_random: bytes,
    server_random: bytes,
    shared_secret: bytes,
    tamper_server_hello: Callable[[bytes], bytes] | None = None,
) -> HandshakeResult:
    """Simulate a handshake; result traffic/transcript are the server view,
    ``client_key``/``client_iv`` are derived from the client's traffic secret."""
    raise NotImplementedError("TODO: implement simulate_handshake")
