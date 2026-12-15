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
    raise NotImplementedError("TODO: implement dh_generate_keypair")


def dh_shared_secret(private_key: int, peer_public: int, p: int = DH_P) -> bytes:
    """Validate peer_public in [2, p - 2] and derive a 32-byte SHA-256 shared key."""
    raise NotImplementedError("TODO: implement dh_shared_secret")


def schnorr_keygen(p: int = DH_P, q: int = DH_Q, g: int = DH_G) -> tuple[int, int]:
    """Generate a Schnorr signing keypair (private_x, public_y) in subgroup of order q."""
    raise NotImplementedError("TODO: implement schnorr_keygen")


def schnorr_sign(
    private_key: int,
    message: bytes,
    p: int = DH_P,
    q: int = DH_Q,
    g: int = DH_G,
) -> tuple[int, int]:
    """Create a deterministic Schnorr signature (R, s) for message."""
    raise NotImplementedError("TODO: implement schnorr_sign")


def schnorr_verify(
    public_key: int,
    message: bytes,
    signature: tuple[int, int],
    p: int = DH_P,
    q: int = DH_Q,
    g: int = DH_G,
) -> bool:
    """Verify a Schnorr signature (R, s) against public_key and message."""
    raise NotImplementedError("TODO: implement schnorr_verify")


def merkle_leaf_hash(data: bytes) -> bytes:
    """Compute domain-separated RFC 6962 leaf hash: SHA256(0x00 || data)."""
    raise NotImplementedError("TODO: implement merkle_leaf_hash")


def merkle_node_hash(left: bytes, right: bytes) -> bytes:
    """Compute domain-separated RFC 6962 node hash: SHA256(0x01 || left || right)."""
    raise NotImplementedError("TODO: implement merkle_node_hash")


class MerkleTree:
    """Binary Merkle tree supporting O(log N) inclusion proofs."""

    def __init__(self, leaves: Sequence[bytes]) -> None:
        raise NotImplementedError("TODO: implement MerkleTree.__init__")

    @property
    def root(self) -> bytes:
        """Return the 32-byte Merkle root (or b'' for an empty tree)."""
        raise NotImplementedError("TODO: implement MerkleTree.root")

    def proof(self, index: int) -> list[tuple[bytes, str]]:
        """Return inclusion proof [(sibling_hash, 'L'|'R'), ...] for leaf at index."""
        raise NotImplementedError("TODO: implement MerkleTree.proof")


def verify_merkle_proof(
    leaf: bytes,
    proof: Sequence[tuple[bytes, str]],
    root: bytes,
) -> bool:
    """Verify a Merkle inclusion proof against root in constant time."""
    raise NotImplementedError("TODO: implement verify_merkle_proof")
