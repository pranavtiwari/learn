# Lesson 08-02: Symmetric Encryption, Padding Oracles & AEAD

**Track:** `08-cryptography-security` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 90 min

---

## 1. Why This Matters

A common developer misconception is: *"My data is encrypted, so attackers can't read or modify it."*

In reality, **encryption without authentication** (confidentiality without integrity) is catastrophically broken. In **CBC mode with PKCS#7 padding**, if a server leaks just **one bit** of information—whether the decrypted padding is valid (`200 OK` vs `400 Bad Padding`)—an attacker can decrypt every byte of the ciphertext **without knowing the key**.

This is why modern systems use **AEAD** (Authenticated Encryption with Associated Data) such as `ChaCha20-Poly1305` or `AES-GCM`: **Encrypt-then-MAC** verifies the authentication tag *before* touching plaintext.

---

## 2. Core Mental Model

### CBC Mode & Why the Padding Oracle Works
In CBC decryption, each 16-byte plaintext block is:
$$P_i = D_K(C_i) \oplus C_{i-1} \quad (\text{where } C_0 = \text{IV})$$
Flipping a byte in $C_{i-1}$ at offset $j$ flips the exact same bit in $P_i[j]$!
Suppose an attacker wants to recover the last byte of $D_K(C_i)$:
1. Pick a crafted block $C'_{i-1}$ and ask the oracle if $(C'_{i-1}, C_i)$ has valid PKCS#7 padding.
2. Try all 256 values for $C'_{i-1}[15]$. When the oracle returns `True`, $D_K(C_i)[15] \oplus C'_{i-1}[15] = \text{0x01}$ (usually—see the `0x02 0x02` disambiguation check!).
3. Once you know $I_i[15] = D_K(C_i)[15]$, the real plaintext byte is $P_i[15] = I_i[15] \oplus C_{i-1}[15]$.
4. Repeat right-to-left for bytes `14, 13, ..., 0`, forcing the oracle to accept padding `0x02`, `0x03`, ..., `0x10`.

### RFC 8439 ChaCha20 & Encrypt-then-MAC AEAD
- **ChaCha20** turns a 256-bit key, 32-bit counter, and 96-bit nonce into a 64-byte pseudorandom keystream block via 20 rounds (10 column + diagonal quarter-round pairs), then XORs the keystream with plaintext. No padding needed!
- **AEAD** derives separate `enc_key` and `mac_key` from `key`, encrypts plaintext with `ChaCha20`, and computes an HMAC-SHA256 tag over `(nonce || len(aad) || aad || len(ciphertext) || ciphertext)`. On decryption, verify the tag in **constant time** *first* and raise `AuthenticationError` on any mismatch.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 08-02
```

Open `work/08-02/symmetric.py` (which provides a 16-byte Feistel block cipher `feistel_encrypt_block` / `feistel_decrypt_block`) and implement:
1. `pkcs7_pad(data: bytes, block_size: int = 16) -> bytes` and `pkcs7_unpad(data: bytes, block_size: int = 16) -> bytes`
2. `cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes` and `cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes`
3. `padding_oracle_attack(iv: bytes, ciphertext: bytes, oracle: Callable[[bytes, bytes], bool], block_size: int = 16) -> bytes`
4. `chacha20_block(key: bytes, counter: int, nonce: bytes) -> bytes` and `chacha20_xor(key: bytes, counter: int, nonce: bytes, data: bytes) -> bytes`
5. `aead_encrypt(key: bytes, nonce: bytes, plaintext: bytes, aad: bytes = b"") -> tuple[bytes, bytes]` and `aead_decrypt(key: bytes, nonce: bytes, ciphertext: bytes, tag: bytes, aad: bytes = b"") -> bytes`

Run the automated test suite (includes a live padding oracle attack AND official RFC 8439 test vectors!):
```bash
./learn test 08-02
```

---

## 4. Further Reading
- [Cryptography "Don't Roll Your Own" Decision Table](../../../guides/crypto-decision-table.md)
- Serge Vaudenay, *Security Flaws Induced by CBC Padding* (EUROCRYPT 2002)
- RFC 8439: *ChaCha20 and Poly1305 for IETF Protocols*
