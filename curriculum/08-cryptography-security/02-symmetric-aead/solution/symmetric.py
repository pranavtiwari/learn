"""Lesson 08-02: Symmetric Encryption, Padding Oracles & AEAD."""

from __future__ import annotations

import hashlib
import hmac
import struct
from typing import Callable

BLOCK_SIZE = 16


class AuthenticationError(ValueError):
    """Raised when AEAD authentication tag verification fails."""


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


def pkcs7_pad(data: bytes, block_size: int = BLOCK_SIZE) -> bytes:
    """Apply PKCS#7 padding to data for the given block_size (1..255)."""
    if not (1 <= block_size <= 255):
        raise ValueError("block_size must be in 1..255")
    pad_len = block_size - (len(data) % block_size)
    return data + bytes([pad_len]) * pad_len


def pkcs7_unpad(data: bytes, block_size: int = BLOCK_SIZE) -> bytes:
    """Validate and strip PKCS#7 padding; raise ValueError if invalid."""
    if not data or len(data) % block_size != 0:
        raise ValueError("invalid padded data length")
    pad_len = data[-1]
    if pad_len < 1 or pad_len > block_size:
        raise ValueError("invalid PKCS#7 padding byte")
    if data[-pad_len:] != bytes([pad_len]) * pad_len:
        raise ValueError("inconsistent PKCS#7 padding bytes")
    return data[:-pad_len]


def cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    """Encrypt plaintext using CBC mode with PKCS#7 padding."""
    if len(iv) != BLOCK_SIZE:
        raise ValueError(f"IV must be {BLOCK_SIZE} bytes")
    padded = pkcs7_pad(plaintext, BLOCK_SIZE)
    prev = iv
    out = bytearray()
    for off in range(0, len(padded), BLOCK_SIZE):
        block = _xor_bytes(padded[off : off + BLOCK_SIZE], prev)
        ct_block = feistel_encrypt_block(key, block)
        out.extend(ct_block)
        prev = ct_block
    return bytes(out)


def cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    """Decrypt ciphertext using CBC mode and strip PKCS#7 padding."""
    if len(iv) != BLOCK_SIZE:
        raise ValueError(f"IV must be {BLOCK_SIZE} bytes")
    if not ciphertext or len(ciphertext) % BLOCK_SIZE != 0:
        raise ValueError("invalid CBC ciphertext length")
    prev = iv
    padded = bytearray()
    for off in range(0, len(ciphertext), BLOCK_SIZE):
        ct_block = ciphertext[off : off + BLOCK_SIZE]
        dec = feistel_decrypt_block(key, ct_block)
        padded.extend(_xor_bytes(dec, prev))
        prev = ct_block
    return pkcs7_unpad(bytes(padded), BLOCK_SIZE)


def padding_oracle_attack(
    iv: bytes,
    ciphertext: bytes,
    oracle: Callable[[bytes, bytes], bool],
    block_size: int = BLOCK_SIZE,
) -> bytes:
    """Recover the exact unpadded plaintext using only a boolean PKCS#7 padding oracle."""
    if len(iv) != block_size or not ciphertext or len(ciphertext) % block_size != 0:
        raise ValueError("invalid IV or ciphertext length")

    blocks = [iv] + [
        ciphertext[i : i + block_size] for i in range(0, len(ciphertext), block_size)
    ]
    recovered_padded = bytearray()

    for b_idx in range(1, len(blocks)):
        orig_prev = blocks[b_idx - 1]
        target = blocks[b_idx]
        intermediate = bytearray(block_size)
        plain_block = bytearray(block_size)

        for pad_len in range(1, block_size + 1):
            pos = block_size - pad_len
            crafted_prev = bytearray(block_size)
            for k in range(pos + 1, block_size):
                crafted_prev[k] = intermediate[k] ^ pad_len

            found = -1
            for guess in range(256):
                crafted_prev[pos] = guess
                if not oracle(bytes(crafted_prev), target):
                    continue
                # Disambiguate true 0x01 from accidental 0x02 0x02 (or longer) on last byte.
                if pad_len == 1 and block_size >= 2:
                    check_prev = bytearray(crafted_prev)
                    check_prev[pos - 1] ^= 1
                    if not oracle(bytes(check_prev), target):
                        continue
                found = guess
                break

            if found == -1:
                raise RuntimeError(f"padding oracle failed to find byte at block {b_idx}, pos {pos}")

            intermediate[pos] = found ^ pad_len
            plain_block[pos] = intermediate[pos] ^ orig_prev[pos]

        recovered_padded.extend(plain_block)

    return pkcs7_unpad(bytes(recovered_padded), block_size)


def _rotl32(v: int, n: int) -> int:
    return ((v << n) & 0xFFFFFFFF) | (v >> (32 - n))


def _quarter_round(state: list[int], a: int, b: int, c: int, d: int) -> None:
    state[a] = (state[a] + state[b]) & 0xFFFFFFFF
    state[d] = _rotl32(state[d] ^ state[a], 16)
    state[c] = (state[c] + state[d]) & 0xFFFFFFFF
    state[b] = _rotl32(state[b] ^ state[c], 12)
    state[a] = (state[a] + state[b]) & 0xFFFFFFFF
    state[d] = _rotl32(state[d] ^ state[a], 8)
    state[c] = (state[c] + state[d]) & 0xFFFFFFFF
    state[b] = _rotl32(state[b] ^ state[c], 7)


def chacha20_block(key: bytes, counter: int, nonce: bytes) -> bytes:
    """Compute a 64-byte RFC 8439 ChaCha20 keystream block."""
    if len(key) != 32:
        raise ValueError("ChaCha20 key must be 32 bytes")
    if len(nonce) != 12:
        raise ValueError("ChaCha20 nonce must be 12 bytes")

    constants = (0x61707865, 0x3320646E, 0x79622D32, 0x6B206574)
    key_words = struct.unpack("<8I", key)
    nonce_words = struct.unpack("<3I", nonce)
    initial = list(constants) + list(key_words) + [counter & 0xFFFFFFFF] + list(nonce_words)
    working = list(initial)

    for _ in range(10):
        # Column rounds
        _quarter_round(working, 0, 4, 8, 12)
        _quarter_round(working, 1, 5, 9, 13)
        _quarter_round(working, 2, 6, 10, 14)
        _quarter_round(working, 3, 7, 11, 15)
        # Diagonal rounds
        _quarter_round(working, 0, 5, 10, 15)
        _quarter_round(working, 1, 6, 11, 12)
        _quarter_round(working, 2, 7, 8, 13)
        _quarter_round(working, 3, 4, 9, 14)

    out_words = [(w + i) & 0xFFFFFFFF for w, i in zip(working, initial)]
    return struct.pack("<16I", *out_words)


def chacha20_xor(key: bytes, counter: int, nonce: bytes, data: bytes) -> bytes:
    """Encrypt/decrypt arbitrary-length data using RFC 8439 ChaCha20."""
    if len(key) != 32:
        raise ValueError("ChaCha20 key must be 32 bytes")
    if len(nonce) != 12:
        raise ValueError("ChaCha20 nonce must be 12 bytes")
    if not data:
        return b""

    out = bytearray(len(data))
    block_counter = counter
    for off in range(0, len(data), 64):
        keystream = chacha20_block(key, block_counter, nonce)
        chunk = data[off : off + 64]
        for i, b in enumerate(chunk):
            out[off + i] = b ^ keystream[i]
        block_counter += 1
    return bytes(out)


def _derive_aead_subkeys(key: bytes) -> tuple[bytes, bytes]:
    if len(key) != 32:
        raise ValueError("AEAD key must be 32 bytes")
    enc_key = hmac.digest(key, b"aead-enc", "sha256")
    mac_key = hmac.digest(key, b"aead-mac", "sha256")
    return enc_key, mac_key


def _compute_aead_tag(mac_key: bytes, nonce: bytes, aad: bytes, ciphertext: bytes) -> bytes:
    auth_input = (
        nonce
        + struct.pack(">Q", len(aad))
        + aad
        + struct.pack(">Q", len(ciphertext))
        + ciphertext
    )
    return hmac.digest(mac_key, auth_input, "sha256")


def aead_encrypt(
    key: bytes,
    nonce: bytes,
    plaintext: bytes,
    aad: bytes = b"",
) -> tuple[bytes, bytes]:
    """Encrypt and authenticate plaintext + AAD using Encrypt-then-MAC ChaCha20-HMAC."""
    enc_key, mac_key = _derive_aead_subkeys(key)
    ciphertext = chacha20_xor(enc_key, 1, nonce, plaintext)
    tag = _compute_aead_tag(mac_key, nonce, aad, ciphertext)
    return ciphertext, tag


def aead_decrypt(
    key: bytes,
    nonce: bytes,
    ciphertext: bytes,
    tag: bytes,
    aad: bytes = b"",
) -> bytes:
    """Verify tag in constant time before decrypting; raise AuthenticationError on failure."""
    enc_key, mac_key = _derive_aead_subkeys(key)
    expected_tag = _compute_aead_tag(mac_key, nonce, aad, ciphertext)
    if not hmac.compare_digest(expected_tag, tag):
        raise AuthenticationError("AEAD authentication tag mismatch")
    return chacha20_xor(enc_key, 1, nonce, ciphertext)
