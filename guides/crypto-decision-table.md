# Cryptography "Don't Roll Your Own" Decision Table

Use standard, vetted cryptographic libraries (`cryptography`, `libsodium`, Go `crypto/*`, RustCrypto)—and pick the **right primitive** for each job.

---

## 1. Primitive Selection Table

| Goal | Use This (Modern Standard) | Avoid / Deprecated | Critical Pitfalls |
|---|---|---|---|
| **Password Hashing** | `Argon2id` (preferred), `scrypt`, or `bcrypt` | MD5, SHA-1, bare SHA-256, unsalted hashes | Never use a fast hash for passwords; always use unique per-user random salt. |
| **General Cryptographic Hash** | `SHA-256`, `SHA-512`, `BLAKE3` | `MD5`, `SHA-1` | Bare `H(key \|\| msg)` is vulnerable to **length-extension attacks** on SHA-256! |
| **Message Authentication (MAC)** | `HMAC-SHA256` or `BLAKE3-keyed` | `SHA256(secret + msg)`, non-constant `==` | Always verify MACs with `hmac.compare_digest` / `subtle.ConstantTimeCompare`. |
| **Symmetric Encryption (AEAD)** | `AES-256-GCM` or `ChaCha20-Poly1305` | `ECB`, unauthenticated `CBC`, `RC4` | **Never reuse a `(key, nonce)` pair**—it breaks confidentiality and authenticity completely! |
| **Key Derivation (from high-entropy secret)** | `HKDF-SHA256` | Ad-hoc hashing or reusing one key for enc+MAC | Always bind context (`info` parameter) to separate keys for different purposes. |
| **Key Exchange (Ephemeral)** | `X25519` (ECDH) | Static RSA key transport, small-prime DH | Combine with authentication (signatures/certs) to prevent MitM. |
| **Digital Signatures** | `Ed25519` (preferred) or `ECDSA (P-256)` | RSA-1024, PKCS#1 v1.5 padding | In ECDSA, nonce reuse or biased $k$ leaks the private signing key (`Ed25519` is deterministic). |
| **Random Tokens / Keys / Nonces** | `secrets` (Python), `crypto/rand` (Go), `OsRng` (Rust) | `random.random()`, `math/rand`, timestamps | Never seed cryptographic tokens with predictable PRNGs or system time. |

---

## 2. Five Golden Rules

1. **Authenticate then decrypt (or use AEAD):** Encryption without integrity (`CBC` alone) invites padding-oracle and bit-flipping attacks. Always use an **AEAD** mode.
2. **Constant-time equality for secrets:** Early-exit string/byte comparison leaks MACs or tokens byte-by-byte via timing side channels.
3. **Separate keys by purpose:** Never use the exact same key for both encryption and signing, or across unrelated tenants/environments without domain separation (`HKDF`).
4. **Rotate keys and version ciphertexts:** Prefix every stored secret/ciphertext with a `key_id` / `version` byte so you can rotate keys cleanly without breaking old data.
5. **Zero trust in client-controlled headers:** Never accept `alg: "none"` in JWTs, verify `iss`/`aud`/`exp`, and never let unvalidated user input pick the verification algorithm.
