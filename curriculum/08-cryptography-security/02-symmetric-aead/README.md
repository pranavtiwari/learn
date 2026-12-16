# Lesson 08-02: Symmetric Encryption, Padding Oracles & AEAD

**Track:** `08-cryptography-security` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 90 min

---

## 1. Why This Matters

A common developer misconception is: *"My data is encrypted, so attackers can't read or modify it."* In reality, **encryption without authentication**—confidentiality without integrity—is catastrophically broken. Across the 2000s and 2010s, major production systems including ASP.NET (`MS10-070`), JavaServer Faces, and TLS 1.0–1.2 CBC cipher suites (POODLE, Lucky 13) fell to **padding oracle attacks**.

Why does a single bit of validation feedback destroy confidentiality? In **CBC mode with PKCS#7 padding**, decryption XORs the previous ciphertext block onto the raw block-cipher output. An active attacker can flip arbitrary bits in a preceding block and watch whether the server responds with `200 OK` / `403 Forbidden` (valid padding) versus `400 Bad Padding` (invalid padding), or even measure a microsecond timing difference in unpadding. With just that one-bit oracle, the attacker recovers every plaintext byte in roughly 128 queries per byte without ever touching the encryption key.

Modern protocols eliminate this entire class of failure with **AEAD** (Authenticated Encryption with Associated Data), such as `ChaCha20-Poly1305` or `AES-GCM`. By streaming XOR keystreams (needing no padding) and verifying a constant-time MAC over the nonce, associated metadata, and ciphertext *before* decrypting, AEAD turns active tampering into an immediate, side-channel-free rejection. Implementing both the attack and the AEAD defense shows firsthand why unauthenticated modes fail and how Encrypt-then-MAC closes the vulnerability.

---

## 2. Core Mental Model

### 2.1 PKCS#7 Padding and CBC Mode

Block ciphers operate on fixed-width blocks (16 bytes here). **PKCS#7 padding** appends $1 \le p \le \text{block\_size}$ bytes, each equal to $p$, where $p = \text{block\_size} - (\text{len(data)} \bmod \text{block\_size})$. When the input is already a block multiple, a full block of `0x10` bytes is appended so unpadding is never ambiguous.

```text
  Encryption:   P_i ──► (XOR C_{i-1}) ──► E_K ──► C_i       (C_0 = IV)

  Decryption:   C_i ──► D_K ──► I_i (intermediate) ──► (XOR C_{i-1}) ──► P_i
                                                           ▲
                                         Flipping C_{i-1}[j] flips P_i[j] directly!
```

Because `C_{i-1}` is XORed *after* `D_K(C_i)`, modifying byte `j` of `C_{i-1}` flips the exact same bits in `P_i[j]` (while scrambling `P_{i-1}`, which an oracle checking only the final block's padding ignores).

### 2.2 Step-by-Step Padding Oracle Attack Trace

Suppose an attacker holds `(IV, C_1, ..., C_m)` and wants to decrypt block `C_i` (with preceding block `C_{i-1}`, where `C_0 = IV`) using only `oracle(q_iv, q_ct) -> bool`:

1. **Attack the last byte (`j = 15`, target padding `0x01`):**
   Craft a 16-byte `C'_{i-1}` (initialized to zeros) and sweep `g` from `0` to `255` at `C'_{i-1}[15]`, querying `oracle(C'_{i-1}, C_i)`. When the oracle returns `True`, the decrypted block ends in valid PKCS#7 padding—almost always `0x01`:
   $$I_i[15] = g \oplus \text{0x01}, \qquad P_i[15] = I_i[15] \oplus C_{i-1}[15]$$
2. **Disambiguate the `0x02 0x02` edge case:**
   What if `(I_i[14] ^ C'_{i-1}[14])` happened to equal `0x02`? Then the guess `g = I_i[15] ^ 0x02` yields `... 0x02 0x02`—which *also* passes the oracle! To verify that the padding is genuinely `0x01`, **flip byte 14** (`C'_{i-1}[14] ^= 0x01`) and query again:
   - If the padding was `0x01`, byte 14 is plaintext and the oracle still returns `True`.
   - If it was an accidental `0x02 0x02`, flipping byte 14 turns it into `0x03 0x02` (`False`), so keep sweeping `g`.
3. **Walk right-to-left (`j = 14, 13, ..., 0`):**
   To recover byte `j`, set `pad_len = 16 - j`, lock every already-known trailing byte `k > j` to `C'_{i-1}[k] = I_i[k] ^ pad_len`, and sweep `C'_{i-1}[j]` until `oracle` returns `True`. Repeating across `(C_{i-1}, C_i)` for every block recovers the entire padded plaintext, which `pkcs7_unpad` strips.

### 2.3 RFC 8439 ChaCha20 Stream Cipher

**ChaCha20** turns a 256-bit key (`32` bytes), a 32-bit block counter, and a 96-bit nonce (`12` bytes) into a 64-byte pseudorandom keystream block—requiring **no padding** for arbitrary-length messages:

```text
  ChaCha20 4x4 uint32 state (little-endian):
  ┌────────────┬────────────┬────────────┬────────────┐
  │ 0x61707865 │ 0x3320646e │ 0x79622d32 │ 0x6b206574 │  "expand 32-byte k"
  │   key[0]   │   key[1]   │   key[2]   │   key[3]   │  256-bit key (8 words)
  │   key[4]   │   key[5]   │   key[6]   │   key[7]   │
  │  counter   │  nonce[0]  │  nonce[1]  │  nonce[2]  │  counter + 96-bit nonce
  └────────────┴────────────┴────────────┴────────────┘
```

It runs 20 rounds (10 iterations alternating 4 **column** quarter-rounds and 4 **diagonal** quarter-rounds), adds the original initial state word-by-word mod $2^{32}$, and serializes the 16 words in little-endian (`<16I`). Encryption and decryption are identical (`data ^ keystream`), incrementing `counter` by `1` for every 64-byte chunk.

### 2.4 Encrypt-then-MAC AEAD & Framing

Combining encryption and MAC wrongly is still broken. Only **Encrypt-then-MAC** verifies integrity *before* touching plaintext:

| Composition | Tag Computed Over | Verifies Before Decrypting? | Verdict |
|---|---|---|---|
| MAC-then-Encrypt (old TLS CBC) | Plaintext | **No** — must decrypt + unpad first | Vulnerable to padding/timing oracles |
| Encrypt-and-MAC (SSH) | Plaintext | No | Leaks plaintext equality across messages |
| **Encrypt-then-MAC (AEAD)** | Nonce + AAD + Ciphertext | **Yes** — constant-time tag check first | **Secure** (chosen-ciphertext resistant) |

This lesson derives independent subkeys `enc_key = HMAC(key, b"aead-enc")` and `mac_key = HMAC(key, b"aead-mac")` (never reuse one key for both), encrypts `plaintext` with `ChaCha20(enc_key, 1, nonce)`, and computes an `HMAC-SHA256` tag over:
```text
nonce || uint64_be(len(aad)) || aad || uint64_be(len(ciphertext)) || ciphertext
```
Explicit 8-byte lengths prevent **boundary-shifting ambiguity**: `(aad=b"ab", ct=b"c")` and `(aad=b"a", ct=b"bc")` produce completely different MAC inputs.

### 2.5 Failure Modes & Edge Cases

- **Lax `pkcs7_unpad` validation:** Must reject empty inputs, non-multiples of `block_size`, `pad_len == 0` or `pad_len > block_size`, and *any* mismatching byte in the trailing `pad_len` slice (e.g., `b"\x01\x02"`).
- **Nonce reuse in ChaCha20:** Encrypting two messages with the same `(key, nonce)` produces identical keystreams, revealing `C1 ^ C2 = P1 ^ P2` and destroying confidentiality.
- **Decrypt-before-verify:** `aead_decrypt` must check the HMAC tag with `hmac.compare_digest` **before** calling `chacha20_xor`, raising `AuthenticationError` on any mismatch in ciphertext, tag, nonce, AAD, or key.
- **Parameter checks:** Validate `block_size` (`1..255`), CBC IV length (`16`), ChaCha20 key (`32` bytes) and nonce (`12` bytes).

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 08-02
```

Open `work/08-02/symmetric.py` (which provides `BLOCK_SIZE = 16`, `AuthenticationError`, and the 4-round Feistel block cipher `feistel_encrypt_block` / `feistel_decrypt_block`) and implement:

1. `pkcs7_pad(data: bytes, block_size: int = 16) -> bytes` and `pkcs7_unpad(data: bytes, block_size: int = 16) -> bytes` — pad to a non-empty multiple of `block_size`; validate and strip padding, raising `ValueError` on invalid padding.
2. `cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes` and `cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes` — 16-byte CBC chaining around `feistel_encrypt_block` / `feistel_decrypt_block` with PKCS#7 padding.
3. `padding_oracle_attack(iv: bytes, ciphertext: bytes, oracle: Callable[[bytes, bytes], bool], block_size: int = 16) -> bytes` — recover the exact unpadded plaintext using only `oracle(q_iv, q_ct)`, handling the `0x01` vs. `0x02 0x02` disambiguation check on the last byte of each block.
4. `chacha20_block(key: bytes, counter: int, nonce: bytes) -> bytes` and `chacha20_xor(key: bytes, counter: int, nonce: bytes, data: bytes) -> bytes` — RFC 8439 ChaCha20 64-byte block function and arbitrary-length stream XOR.
5. `aead_encrypt(key: bytes, nonce: bytes, plaintext: bytes, aad: bytes = b"") -> tuple[bytes, bytes]` and `aead_decrypt(key: bytes, nonce: bytes, ciphertext: bytes, tag: bytes, aad: bytes = b"") -> bytes` — domain-separated `enc_key` / `mac_key` derivation, length-prefixed HMAC-SHA256 authentication over `(nonce, aad, ciphertext)`, and constant-time tag verification before decryption (raising `AuthenticationError` on failure).

Run the automated test suite (which runs a live padding oracle attack and official RFC 8439 test vectors):
```bash
./learn test 08-02
```

---

## 4. Further Reading

- [Cryptography "Don't Roll Your Own" Decision Table](../../../guides/crypto-decision-table.md)
- Serge Vaudenay, *Security Flaws Induced by CBC Padding — Applications to SSL, IPSEC, WTLS...* (EUROCRYPT 2002) — the original padding oracle attack paper.
- **RFC 8439** — *ChaCha20 and Poly1305 for IETF Protocols* (sections 2.3 and 2.4 match this lesson's exact test vectors).
- Mihir Bellare & Chanathip Namprempre, *Authenticated Encryption: Relations among notions and analysis of the generic composition paradigm* (ASIACRYPT 2000) — why Encrypt-then-MAC is strictly stronger than MAC-then-Encrypt.
