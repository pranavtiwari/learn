"""Lesson 08-02: Symmetric Encryption, Padding Oracles & AEAD."""

from __future__ import annotations

import hashlib
import hmac
import struct
from typing import Callable

BLOCK_SIZE = 16


class AuthenticationError(ValueError):
    """Raised when AEAD authentication tag verification fails."""


# ---------------------------------------------------------------------------
# Provided 16-byte Block Cipher (4-round Luby-Rackoff Feistel PRP)
# Do NOT modify these helpers; use them in cbc_encrypt / cbc_decrypt.
# ---------------------------------------------------------------------------
def _xor_bytes(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def _feistel_round_fn(key: bytes, round_idx: int, half: bytes) -> bytes:
    return hashlib.sha256(key + bytes([round_idx]) + half).digest()[:8]


def feistel_encrypt_block(key: bytes, block: bytes) -> bytes:
    """Encrypt a single 16-byte block using a 4-round Feistel cipher."""
    if len(block) != BLOCK_SIZE:
        raise ValueError(f"block must be {BLOCK_SIZE} bytes")
    left, right = block[:8], block[8:]
    for r in range(4):
        f = _feistel_round_fn(key, r, right)
        left, right = right, _xor_bytes(left, f)
    return left + right


def feistel_decrypt_block(key: bytes, block: bytes) -> bytes:
    """Decrypt a single 16-byte block encrypted by feistel_encrypt_block."""
    if len(block) != BLOCK_SIZE:
        raise ValueError(f"block must be {BLOCK_SIZE} bytes")
    left, right = block[:8], block[8:]
    for r in reversed(range(4)):
        f = _feistel_round_fn(key, r, left)
        left, right = _xor_bytes(right, f), left
    return left + right


# ---------------------------------------------------------------------------
# Exercise TODOs
# ---------------------------------------------------------------------------
def pkcs7_pad(data: bytes, block_size: int = BLOCK_SIZE) -> bytes:
    """Apply PKCS#7 padding to data for the given block_size (1..255)."""
    raise NotImplementedError("TODO: implement pkcs7_pad")


def pkcs7_unpad(data: bytes, block_size: int = BLOCK_SIZE) -> bytes:
    """Validate and strip PKCS#7 padding; raise ValueError if invalid."""
    raise NotImplementedError("TODO: implement pkcs7_unpad")


def cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    """Encrypt plaintext using CBC mode with PKCS#7 padding."""
    raise NotImplementedError("TODO: implement cbc_encrypt")


def cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    """Decrypt ciphertext using CBC mode and strip PKCS#7 padding."""
    raise NotImplementedError("TODO: implement cbc_decrypt")


def padding_oracle_attack(
    iv: bytes,
    ciphertext: bytes,
    oracle: Callable[[bytes, bytes], bool],
    block_size: int = BLOCK_SIZE,
) -> bytes:
    """Recover the exact unpadded plaintext using only a boolean PKCS#7 padding oracle."""
    raise NotImplementedError("TODO: implement padding_oracle_attack")


def chacha20_block(key: bytes, counter: int, nonce: bytes) -> bytes:
    """Compute a 64-byte RFC 8439 ChaCha20 keystream block."""
    raise NotImplementedError("TODO: implement chacha20_block")


def chacha20_xor(key: bytes, counter: int, nonce: bytes, data: bytes) -> bytes:
    """Encrypt/decrypt arbitrary-length data using RFC 8439 ChaCha20."""
    raise NotImplementedError("TODO: implement chacha20_xor")


def aead_encrypt(
    key: bytes,
    nonce: bytes,
    plaintext: bytes,
    aad: bytes = b"",
) -> tuple[bytes, bytes]:
    """Encrypt and authenticate plaintext + AAD using Encrypt-then-MAC ChaCha20-HMAC."""
    raise NotImplementedError("TODO: implement aead_encrypt")


def aead_decrypt(
    key: bytes,
    nonce: bytes,
    ciphertext: bytes,
    tag: bytes,
    aad: bytes = b"",
) -> bytes:
    """Verify tag in constant time before decrypting; raise AuthenticationError on failure."""
    raise NotImplementedError("TODO: implement aead_decrypt")
