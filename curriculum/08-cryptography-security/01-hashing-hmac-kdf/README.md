# Lesson 08-01: Hashing, HMAC, Constant-Time Comparison & Password KDFs

**Track:** `08-cryptography-security` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

> Reference: Keep [Crypto Decision Table](../../../guides/crypto-decision-table.md) handy while working through this track.

---

## 1. Why This Matters

Most real-world cryptographic failures aren't broken math—they are **misused primitives**:
- Authenticating messages with `SHA256(secret || msg)` instead of HMAC (vulnerable to **length-extension attacks**).
- Comparing MACs or API tokens with `==` (leaks secret bytes one at a time via **timing side-channels**).
- Hashing passwords with fast hashes (`SHA-256`) instead of slow, salted **Key Derivation Functions (KDFs)**.

In this lesson, you'll build these foundational primitives from first principles using only `hashlib` and `secrets`.

---

## 2. Core Mental Models

### 1. Why `H(key || msg)` Breaks — and How HMAC Fixes It
Merkle–Damgård hashes like SHA-256 process 64-byte blocks sequentially, outputting the internal compression state. Given only `SHA256(key || msg)` and `len(key || msg)`, an attacker can append extra bytes `suffix` and compute `SHA256(key || msg || padding || suffix)` **without knowing `key`**.

**RFC 2104 HMAC-SHA256** solves this by nesting two hashes with a 64-byte block key $K'$:
1. If `len(key) > 64`: `key = sha256(key).digest()`
2. Pad `key` on the right with `0x00` bytes to 64 bytes (`K'`).
3. Define:
   - `ipad = K' XOR (0x36 * 64)`
   - `opad = K' XOR (0x5c * 64)`
4. Return:
   ```text
   HMAC(key, msg) = SHA256(opad || SHA256(ipad || msg))
   ```

### 2. Constant-Time Comparison
Python's `a == b` stops at the first differing byte. Over a fast network or local IPC, an attacker can measure response-time differences to guess a signature byte by byte.

**Constant-time comparison** always inspects every byte:
```python
if len(a) != len(b):
    return False
diff = 0
for x, y in zip(a, b):
    diff |= x ^ y
return diff == 0
```
*(In production, always use `hmac.compare_digest`, which is implemented in C without Python interpreter branch jitter.)*

### 3. Salted Slow Password Hashing (KDFs)
GPUs can compute **billions of SHA-256 hashes per second**. Password storage requires:
- A unique **random salt** (`16` bytes via `secrets.token_bytes(16)`) to defeat rainbow tables and identical-password detection.
- A **work factor** (e.g., `100,000+` iterations of `PBKDF2-HMAC-SHA256`, or memory-hard `Argon2id` / `scrypt`).
- Self-describing storage format: `pbkdf2_sha256$<iterations>$<salt_hex>$<digest_hex>`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 08-01
```

Open `work/08-01/crypto_primitives.py` and implement **without** using `hmac.new` or `hmac.compare_digest`:
1. `constant_time_compare(a, b)` — XOR all bytes without short-circuiting.
2. `hmac_sha256(key, message)` — RFC 2104 HMAC using `hashlib.sha256`.
3. `hash_password(password, iterations=100_000, salt=None)` — returns `"pbkdf2_sha256$<iterations>$<salt_hex>$<dk_hex>"` using `hashlib.pbkdf2_hmac("sha256", ..., dklen=32)`.
4. `verify_password(password, stored_hash)` — parses stored format, recomputes digest, and verifies with `constant_time_compare` (never raises on malformed input; returns `False`).
5. `sign_token(payload, secret, ttl_seconds=3600, now=None)` — injects `"exp": now_ts + ttl_seconds`, serializes canonical JSON, base64url-encodes payload & HMAC signature as `"<b64_payload>.<b64_sig>"`.
6. `verify_token(token, secret, now=None)` — verifies format, HMAC signature via `constant_time_compare`, and checks `payload["exp"] > now_ts` (returns decoded `dict` or `None`).

Run the automated test suite:
```bash
./learn test 08-01
```
