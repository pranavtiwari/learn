"""Lesson 08-03: Public-Key Crypto, Diffie-Hellman, Schnorr Signatures & Merkle Proofs."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import struct
from typing import Sequence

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


def dh_generate_keypair(p: int = DH_P, g: int = DH_G) -> tuple[int, int]:
    """Generate an ephemeral Diffie-Hellman (private_key, public_key) pair."""
    if p < 7:
        raise ValueError("prime modulus p is too small")
    priv = secrets.randbelow(p - 3) + 2
    pub = pow(g, priv, p)
    return priv, pub


def dh_shared_secret(private_key: int, peer_public: int, p: int = DH_P) -> bytes:
    """Validate peer_public in [2, p - 2] and derive a 32-byte SHA-256 shared key."""
    if peer_public < 2 or peer_public > p - 2:
        raise ValueError("invalid peer public key (outside [2, p - 2])")
    if private_key < 1 or private_key >= p - 1:
        raise ValueError("invalid private key")
    shared = pow(peer_public, private_key, p)
    byte_len = (p.bit_length() + 7) // 8
    return hashlib.sha256(shared.to_bytes(byte_len, "big")).digest()


def _schnorr_challenge(R: int, public_key: int, message: bytes, p: int, q: int) -> int:
    byte_len = (p.bit_length() + 7) // 8
    h = hashlib.sha256(
        b"schnorr-chal"
        + R.to_bytes(byte_len, "big")
        + public_key.to_bytes(byte_len, "big")
        + struct.pack(">Q", len(message))
        + message
    ).digest()
    return int.from_bytes(h, "big") % q


def schnorr_keygen(p: int = DH_P, q: int = DH_Q, g: int = DH_G) -> tuple[int, int]:
    """Generate a Schnorr signing keypair (private_x, public_y) in subgroup of order q."""
    if q < 3:
        raise ValueError("subgroup order q is too small")
    priv = secrets.randbelow(q - 1) + 1
    pub = pow(g, priv, p)
    return priv, pub


def schnorr_sign(
    private_key: int,
    message: bytes,
    p: int = DH_P,
    q: int = DH_Q,
    g: int = DH_G,
) -> tuple[int, int]:
    """Create a deterministic Schnorr signature (R, s) for message."""
    if not (1 <= private_key < q):
        raise ValueError("private_key must be in [1, q - 1]")
    pub = pow(g, private_key, p)
    q_len = (q.bit_length() + 7) // 8
    nonce_digest = hashlib.sha256(
        b"schnorr-nonce"
        + private_key.to_bytes(q_len, "big")
        + struct.pack(">Q", len(message))
        + message
    ).digest()
    k = (int.from_bytes(nonce_digest, "big") % (q - 1)) + 1
    R = pow(g, k, p)
    e = _schnorr_challenge(R, pub, message, p, q)
    s = (k + e * private_key) % q
    return R, s


def schnorr_verify(
    public_key: int,
    message: bytes,
    signature: tuple[int, int],
    p: int = DH_P,
    q: int = DH_Q,
    g: int = DH_G,
) -> bool:
    """Verify a Schnorr signature (R, s) against public_key and message."""
    R, s = signature
    if not (1 < public_key < p):
        return False
    if not (1 < R < p) or not (0 <= s < q):
        return False
    e = _schnorr_challenge(R, public_key, message, p, q)
    lhs = pow(g, s, p)
    rhs = (R * pow(public_key, e, p)) % p
    return lhs == rhs


def merkle_leaf_hash(data: bytes) -> bytes:
    """Compute domain-separated RFC 6962 leaf hash: SHA256(0x00 || data)."""
    return hashlib.sha256(b"\x00" + data).digest()


def merkle_node_hash(left: bytes, right: bytes) -> bytes:
    """Compute domain-separated RFC 6962 node hash: SHA256(0x01 || left || right)."""
    return hashlib.sha256(b"\x01" + left + right).digest()


class MerkleTree:
    """Binary Merkle tree supporting O(log N) inclusion proofs."""

    def __init__(self, leaves: Sequence[bytes]) -> None:
        self._leaf_count = len(leaves)
        self._levels: list[list[bytes]] = []
        if not leaves:
            self._root = b""
            return

        level = [merkle_leaf_hash(item) for item in leaves]
        self._levels.append(level)
        while len(level) > 1:
            padded = level if len(level) % 2 == 0 else level + [level[-1]]
            level = [
                merkle_node_hash(padded[i], padded[i + 1])
                for i in range(0, len(padded), 2)
            ]
            self._levels.append(level)
        self._root = level[0]

    @property
    def root(self) -> bytes:
        """Return the 32-byte Merkle root (or b'' for an empty tree)."""
        return self._root

    def proof(self, index: int) -> list[tuple[bytes, str]]:
        """Return inclusion proof [(sibling_hash, 'L'|'R'), ...] for leaf at index."""
        if index < 0 or index >= self._leaf_count:
            raise IndexError(f"leaf index {index} out of range [0, {self._leaf_count})")

        steps: list[tuple[bytes, str]] = []
        idx = index
        for level in self._levels[:-1]:
            padded = level if len(level) % 2 == 0 else level + [level[-1]]
            if idx % 2 == 0:
                steps.append((padded[idx + 1], "R"))
            else:
                steps.append((padded[idx - 1], "L"))
            idx //= 2
        return steps


def verify_merkle_proof(
    leaf: bytes,
    proof: Sequence[tuple[bytes, str]],
    root: bytes,
) -> bool:
    """Verify a Merkle inclusion proof against root in constant time."""
    if not root:
        return False
    cur = merkle_leaf_hash(leaf)
    for sibling, side in proof:
        if side == "R":
            cur = merkle_node_hash(cur, sibling)
        elif side == "L":
            cur = merkle_node_hash(sibling, cur)
        else:
            return False
    return hmac.compare_digest(cur, root)
