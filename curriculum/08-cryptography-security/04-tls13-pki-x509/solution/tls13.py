"""Lesson 08-04: TLS 1.3 key schedule, handshake simulation & PKI chains.

Implements the RFC 8446 3-stage HKDF key schedule (early -> handshake ->
master), transcript-bound Finished MACs, and asymmetric PKI chain
verification using deterministic Schnorr signatures over RFC 3526 Group 14
(2048-bit MODP).  The shared secret passed to the handshake functions is
injected and stands in for the secret that a real (EC)DHE key exchange
would derive.  This module is educational and must never be used in production.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, replace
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
_MOD_BYTES = (DH_P.bit_length() + 7) // 8  # 256 bytes

_HASH_LEN = 32
_MAX_EXPAND_LEN = 255 * _HASH_LEN  # 8160 bytes per RFC 5869 §2.3
_ZERO_SALT = b"\x00" * 32
_EMPTY_HASH = hashlib.sha256(b"").digest()


# --------------------------------------------------------------------------
# HKDF (RFC 5869) and the TLS 1.3 key schedule (RFC 8446 section 7.1)
# --------------------------------------------------------------------------

def hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    """PRK = HMAC-SHA256(salt, IKM); an empty salt means 32 zero bytes."""
    if not salt:
        salt = _ZERO_SALT
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    """Standard HKDF-Expand: T(i) = HMAC(PRK, T(i-1) || info || byte(i))."""
    if length < 0 or length > _MAX_EXPAND_LEN:
        raise ValueError(f"length must be between 0 and {_MAX_EXPAND_LEN}")
    out = b""
    block = b""
    counter = 1
    while len(out) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        out += block
        counter += 1
    return out[:length]


def hkdf_expand_label(secret: bytes, label: str, context: bytes, length: int) -> bytes:
    """RFC 8446 HKDF-Expand-Label with HkdfLabel struct encoding.

    info = uint16(length) || opaque label<1..255> || opaque context<0..255>
    where the label is ``b"tls13 " + label``.
    """
    if length < 0 or length > _MAX_EXPAND_LEN:
        raise ValueError(f"length must be between 0 and {_MAX_EXPAND_LEN}")
    full_label = b"tls13 " + label.encode("utf-8")
    if len(full_label) > 255:
        raise ValueError("label too long")
    if len(context) > 255:
        raise ValueError("context too long")
    info = (
        length.to_bytes(2, "big")
        + bytes([len(full_label)])
        + full_label
        + bytes([len(context)])
        + context
    )
    return hkdf_expand(secret, info, length)


def derive_secret(secret: bytes, label: str, transcript_hash: bytes) -> bytes:
    """Derive a 32-byte TLS 1.3 secret bound to the transcript hash."""
    return hkdf_expand_label(secret, label, transcript_hash, _HASH_LEN)


def _derive_handshake_secret(shared_secret: bytes) -> bytes:
    """RFC 8446 §7.1 stages 1-2: Early Secret -> derived -> Handshake Secret."""
    early_secret = hkdf_extract(_ZERO_SALT, _ZERO_SALT)
    derived1 = derive_secret(early_secret, "derived", _EMPTY_HASH)
    return hkdf_extract(derived1, shared_secret)


def _derive_master_secret(handshake_secret: bytes) -> bytes:
    """RFC 8446 §7.1 stage 3: Handshake Secret -> derived -> Master Secret."""
    derived2 = derive_secret(handshake_secret, "derived", _EMPTY_HASH)
    return hkdf_extract(derived2, _ZERO_SALT)


def traffic_secrets(shared_secret: bytes, transcript_hash: bytes) -> tuple[bytes, bytes]:
    """Handshake traffic secrets from the (simulated ECDHE) shared secret."""
    handshake_secret = _derive_handshake_secret(shared_secret)
    client = derive_secret(handshake_secret, "c hs traffic", transcript_hash)
    server = derive_secret(handshake_secret, "s hs traffic", transcript_hash)
    return client, server


def application_traffic_secrets(
    shared_secret: bytes, transcript_hash: bytes
) -> tuple[bytes, bytes]:
    """Application traffic secrets derived from the RFC 8446 Master Secret."""
    handshake_secret = _derive_handshake_secret(shared_secret)
    master_secret = _derive_master_secret(handshake_secret)
    client = derive_secret(master_secret, "c ap traffic", transcript_hash)
    server = derive_secret(master_secret, "s ap traffic", transcript_hash)
    return client, server


def key_iv(traffic_secret: bytes) -> tuple[bytes, bytes]:
    """Per-direction traffic key (16 bytes) and IV (12 bytes), empty context."""
    key = hkdf_expand_label(traffic_secret, "key", b"", 16)
    iv = hkdf_expand_label(traffic_secret, "iv", b"", 12)
    return key, iv


def finished_mac(traffic_secret: bytes, transcript_hash: bytes) -> bytes:
    """Finished MAC: HMAC-SHA256(finished_key, transcript_hash)."""
    finished_key = hkdf_expand_label(traffic_secret, "finished", b"", _HASH_LEN)
    return hmac.new(finished_key, transcript_hash, hashlib.sha256).digest()


def verify_finished(traffic_secret: bytes, transcript_hash: bytes, mac: bytes) -> bool:
    """Constant-time check of a Finished MAC under the given traffic secret."""
    expected = finished_mac(traffic_secret, transcript_hash)
    return hmac.compare_digest(expected, mac)


# --------------------------------------------------------------------------
# Deterministic Schnorr signatures over RFC 3526 Group 14 (2048-bit MODP)
# --------------------------------------------------------------------------

def _secret_to_scalar(secret: bytes) -> int:
    if not secret:
        raise ValueError("secret must not be empty")
    prk = hkdf_extract(b"tls13-schnorr-key", secret)
    okm = hkdf_expand(prk, b"scalar", _MOD_BYTES + 16)
    return (int.from_bytes(okm, "big") % (DH_Q - 1)) + 1


def _schnorr_challenge(r_val: int, pub_val: int, msg: bytes) -> int:
    h = hashlib.sha256(
        b"tls13-schnorr-chal"
        + r_val.to_bytes(_MOD_BYTES, "big")
        + pub_val.to_bytes(_MOD_BYTES, "big")
        + len(msg).to_bytes(8, "big")
        + msg
    ).digest()
    return int.from_bytes(h, "big") % DH_Q


def derive_public_key(secret: bytes) -> bytes:
    """Derive the 256-byte Group 14 Schnorr public key g^x mod p from ``secret``."""
    x = _secret_to_scalar(secret)
    return pow(DH_G, x, DH_P).to_bytes(_MOD_BYTES, "big")


def schnorr_sign(secret: bytes, msg: bytes) -> bytes:
    """Create a deterministic 512-byte Schnorr signature (R || s) over ``msg``."""
    x = _secret_to_scalar(secret)
    pub = pow(DH_G, x, DH_P)
    nonce_prk = hkdf_extract(x.to_bytes(_MOD_BYTES, "big"), b"tls13-schnorr-nonce" + msg)
    nonce_okm = hkdf_expand(nonce_prk, b"nonce", _MOD_BYTES + 16)
    k = (int.from_bytes(nonce_okm, "big") % (DH_Q - 1)) + 1
    r_val = pow(DH_G, k, DH_P)
    e = _schnorr_challenge(r_val, pub, msg)
    s = (k + e * x) % DH_Q
    return r_val.to_bytes(_MOD_BYTES, "big") + s.to_bytes(_MOD_BYTES, "big")


def schnorr_verify(public_key: bytes, msg: bytes, sig: bytes) -> bool:
    """Verify a Schnorr signature (R || s) against ``public_key`` and ``msg``."""
    if (
        not isinstance(public_key, (bytes, bytearray))
        or not isinstance(sig, (bytes, bytearray))
        or len(public_key) != _MOD_BYTES
        or len(sig) != 2 * _MOD_BYTES
    ):
        return False
    pub = int.from_bytes(public_key, "big")
    r_val = int.from_bytes(sig[:_MOD_BYTES], "big")
    s = int.from_bytes(sig[_MOD_BYTES:], "big")
    if not (1 < pub < DH_P - 1) or pow(pub, DH_Q, DH_P) != 1:
        return False
    if not (1 < r_val < DH_P - 1) or not (0 <= s < DH_Q):
        return False
    e = _schnorr_challenge(r_val, pub, msg)
    lhs = pow(DH_G, s, DH_P)
    rhs = (r_val * pow(pub, e, DH_P)) % DH_P
    return lhs == rhs


# --------------------------------------------------------------------------
# Certificates (asymmetric X.509-style PKI with Schnorr signatures)
# --------------------------------------------------------------------------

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
    payload = {
        "subject": cert.subject,
        "issuer": cert.issuer,
        "san_dns": list(cert.san_dns),
        "not_before": cert.not_before,
        "not_after": cert.not_after,
        "serial": cert.serial,
        "is_ca": cert.is_ca,
        "key_usage": sorted(cert.key_usage),
        "public_key": cert.public_key.hex(),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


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
    unsigned = Certificate(
        subject=subject,
        issuer=issuer,
        san_dns=tuple(san_dns),
        not_before=not_before,
        not_after=not_after,
        serial=serial,
        is_ca=is_ca,
        key_usage=frozenset(key_usage),
        public_key=bytes(public_key),
        signature=b"",
    )
    signature = schnorr_sign(issuer_secret, certificate_body(unsigned))
    return replace(unsigned, signature=signature)


@dataclass(frozen=True)
class ChainResult:
    ok: bool
    errors: tuple[str, ...]


def _san_matches(pattern: str, hostname: str) -> bool:
    if not pattern or not hostname or "*" in hostname:
        return False
    pattern = pattern.lower()
    hostname = hostname.lower()
    if pattern == hostname:
        return True
    if pattern.startswith("*."):
        rest = pattern[2:]
        if "." not in rest or "*" in rest:
            return False
        suffix = "." + rest
        if hostname.endswith(suffix):
            leftmost = hostname[: -len(suffix)]
            return bool(leftmost) and "." not in leftmost
    return False


def verify_chain(
    leaf: Certificate,
    intermediates: Sequence[Certificate],
    trust_roots: Mapping[str, bytes],
    hostname: str,
    now: int,
    required_usage: str = "server_auth",
) -> ChainResult:
    """Verify leaf -> ... -> trusted root, validity, usage and hostname.

    ``trust_roots`` maps each trusted CA subject to its public key (from
    ``derive_public_key``).  Every link in ``leaf -> inter -> root`` is
    verified asymmetrically against ``issuer_cert.public_key`` (for
    intermediates) or ``trust_roots[current.issuer]`` (for trust anchors).
    Error codes are appended in leaf-to-root encounter order, with
    ``hostname-mismatch`` last.
    """
    errors: list[str] = []

    def check_validity(cert: Certificate) -> None:
        if cert.not_before > cert.not_after:
            errors.append(f"invalid-validity:{cert.subject}")
        elif now < cert.not_before:
            errors.append(f"not-yet-valid:{cert.subject}")
        elif now > cert.not_after:
            errors.append(f"expired:{cert.subject}")

    def check_signature(cert: Certificate, pubkey: bytes) -> None:
        if not schnorr_verify(pubkey, certificate_body(cert), cert.signature):
            errors.append(f"bad-signature:{cert.subject}")

    # Leaf checks first.
    check_validity(leaf)
    if required_usage not in leaf.key_usage:
        errors.append(f"missing-usage:{leaf.subject}:{required_usage}")

    visited_subjects: set[str] = {leaf.subject}
    current = leaf
    terminated = False
    broken = False
    for _hop in range(10):
        if current.issuer == current.subject:
            # Self-signed certificate: only trusted if it is a trust root.
            anchor_pk = trust_roots.get(current.subject)
            if anchor_pk is None:
                errors.append(f"untrusted-root:{current.issuer}")
            else:
                check_signature(current, anchor_pk)
            terminated = True
            break

        issuer_cert = None
        for candidate in intermediates:
            if candidate.subject == current.issuer:
                issuer_cert = candidate
                break

        anchor_pk = trust_roots.get(current.issuer)
        if anchor_pk is not None:
            check_signature(current, anchor_pk)
        elif issuer_cert is not None:
            check_signature(current, issuer_cert.public_key)

        if issuer_cert is None:
            if anchor_pk is not None:
                # Issuer is a trust anchor whose cert was not supplied;
                # the chain terminates at the trusted anchor.
                terminated = True
            else:
                errors.append(f"broken-chain:{current.subject}")
                broken = True
            break

        if issuer_cert.subject in visited_subjects:
            errors.append(f"chain-cycle:{issuer_cert.subject}")
            broken = True
            break
        visited_subjects.add(issuer_cert.subject)

        check_validity(issuer_cert)
        if not issuer_cert.is_ca:
            errors.append(f"not-ca:{issuer_cert.subject}")
        if "cert_sign" not in issuer_cert.key_usage:
            errors.append(f"missing-usage:{issuer_cert.subject}:cert_sign")
        current = issuer_cert

    if not terminated and not broken:
        errors.append("chain-too-long")

    # Hostname verification against the leaf SANs, always last.
    if not any(_san_matches(pattern, hostname) for pattern in leaf.san_dns):
        errors.append("hostname-mismatch")

    return ChainResult(ok=not errors, errors=tuple(errors))


# --------------------------------------------------------------------------
# Handshake simulation (shared secret injected; stands in for ECDHE)
# --------------------------------------------------------------------------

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
    """ClientHello: version (0x0304) || random || count || supported ciphers.

    Note: RFC 8446 sends legacy_version 0x0303 on the wire and puts 0x0304 in
    the supported_versions extension; this simplified framing encodes 0x0304 directly.
    """
    if len(random32) != 32:
        raise ValueError("random32 must be exactly 32 bytes")
    return (
        b"\x03\x04"
        + random32
        + (2).to_bytes(2, "big")
        + (0x1301).to_bytes(2, "big")
        + (0x1302).to_bytes(2, "big")
    )


def encode_server_hello(random32: bytes, cipher: int) -> bytes:
    """ServerHello: version (0x0304) || random || chosen cipher.

    Note: RFC 8446 sends legacy_version 0x0303 on the wire and puts 0x0304 in
    the supported_versions extension; this simplified framing encodes 0x0304 directly.
    """
    if len(random32) != 32:
        raise ValueError("random32 must be exactly 32 bytes")
    if cipher not in (0x1301, 0x1302):
        raise ValueError("unsupported cipher")
    return b"\x03\x04" + random32 + cipher.to_bytes(2, "big")


def simulate_handshake(
    client_random: bytes,
    server_random: bytes,
    shared_secret: bytes,
    tamper_server_hello: Callable[[bytes], bytes] | None = None,
) -> HandshakeResult:
    """Simulate a TLS 1.3 1-RTT handshake from both peers' viewpoints.

    The server hashes the ServerHello it sent; the client hashes the one it
    received (after ``tamper_server_hello``, modelling a MITM).  Traffic
    secrets derived from differing transcripts differ, so the client's
    Finished verification fails on tampering.  ``transcript_hash`` and the
    traffic secrets in the result are the *server's* view; ``client_key`` /
    ``client_iv`` are derived from the *client's* traffic secret.
    """
    client_hello = encode_client_hello(client_random)
    server_hello_sent = encode_server_hello(server_random, 0x1301)
    server_hello_seen = (
        tamper_server_hello(server_hello_sent)
        if tamper_server_hello is not None
        else server_hello_sent
    )

    # Server view.
    server_transcript = hashlib.sha256(client_hello + server_hello_sent).digest()
    server_client_traffic, server_traffic = traffic_secrets(shared_secret, server_transcript)
    server_finished = finished_mac(server_traffic, server_transcript)

    # Client view (sees whatever arrived, tampered or not).
    client_transcript = hashlib.sha256(client_hello + server_hello_seen).digest()
    client_traffic, client_server_traffic = traffic_secrets(shared_secret, client_transcript)
    # The client verifies the server Finished under ITS OWN server-traffic
    # secret and ITS transcript; any tampering changes both.
    verified = verify_finished(client_server_traffic, client_transcript, server_finished)

    client_key, client_iv = key_iv(client_traffic)
    return HandshakeResult(
        transcript_hash=server_transcript,
        client_traffic=server_client_traffic,
        server_traffic=server_traffic,
        client_key=client_key,
        client_iv=client_iv,
        server_finished=server_finished,
        verified=verified,
    )
