# Lesson 08-01: Hashing, HMAC, Constant-Time Comparison & Password KDFs

**Track:** `08-cryptography-security` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

> Reference: Keep [Crypto Decision Table](../../../guides/crypto-decision-table.md) handy while working through this track.

---

## 1. Why This Matters

Most real-world cryptographic breaches do not break SHA-256 or AES math—they exploit **misused primitives** at application boundaries. In 2009, Flickr's API signature scheme used `MD5(secret || params)`, letting attackers forge requests via **length-extension attacks** without knowing the secret. Early Xbox 360 boot checks and web HMAC verifiers leaked signatures byte-by-byte through **timing side-channels** from early-exit `==` comparisons. And countless breached password databases were cracked in hours because engineers stored bare `SHA-256(password)` digests that GPUs compute at billions of guesses per second.

Each primitive in this lesson closes a specific failure class: **HMAC** isolates Merkle–Damgård internal state from attackers; **constant-time comparison** removes data-dependent branching when checking secrets; and **salted, iterated Key Derivation Functions (KDFs)** raise per-guess cost by orders of magnitude while defeating rainbow tables.

Building these primitives from scratch with only `hashlib` and `secrets`—without calling `hmac.new` or `hmac.compare_digest`—cements the invariants (key normalization, dual padding, branchless accumulation, and canonical token framing) behind trustworthy authentication.

---

## 2. Core Mental Model

### 2.1 Merkle–Damgård Hashing and Length-Extension Attacks

SHA-256 is built on the **Merkle–Damgård construction**. It pads an input message to a multiple of its **64-byte block size** (appending a `0x80` byte, zero bytes, and a 64-bit big-endian bit length) and runs a compression function sequentially across each block, updating an internal 256-bit chaining state. Crucially, the final output digest *is* that internal state.

```text
  [ key || msg || pad(len) ] ──► Block 1 ──► Block 2 ──► ... ──► H_n = SHA256(key || msg)
                                                                       │
  Attacker knows H_n and len(key || msg), NOT key!                     ▼
  Initialize SHA-256 state to H_n ──► feed [ suffix || pad(new_len) ] ──► valid tag for:
                                                                          key || msg || pad || suffix
```

Because `H_n` exposes everything needed to resume compression, an attacker who observes `tag = SHA256(secret || "user=alice")` and guesses `len(secret)` can forge a valid signature for `secret || "user=alice" || pad || "&role=admin"` with zero knowledge of `secret`. (Meanwhile, putting the key at the end as `SHA256(msg || secret)` breaks if the hash ever suffers a collision: if `H(m1) == H(m2)`, their tags match for every key.)

### 2.2 RFC 2104 HMAC-SHA256 Construction

**HMAC** defeats length extension by wrapping the message in two keyed hash invocations with distinct padding constants:

1. **Normalize the key to the 64-byte block size ($B = 64$):**
   - If `len(key) > 64`, replace `key` with `sha256(key).digest()` (32 bytes).
   - Right-pad `key` with `0x00` bytes to 64 bytes to form $K'$.
2. **Derive two domain-separated block keys:**
   - `ipad = K' XOR (0x36 * 64)` (inner pad)
   - `opad = K' XOR (0x5c * 64)` (outer pad)
3. **Compute the nested digest:**
   ```text
   HMAC-SHA256(key, msg) = SHA256( opad || SHA256(ipad || msg) )
   ```

| Scheme | Vulnerable to Length Extension? | Collision Resistance Required? | Verdict |
|---|---|---|---|
| `SHA256(key \|\| msg)` | **Yes** — leaks chaining state | Yes | Broken; never use |
| `SHA256(msg \|\| key)` | No | **Yes** — any collision forges tags | Fragile; avoid |
| `HMAC-SHA256(key, msg)` | **No** — inner hash sealed inside keyed outer hash | **No** — relies on weaker PRF property | **Standard MAC** |

Because the inner hash outputs a fixed 32-byte digest wrapped inside an outer compression keyed by `opad`, extending the inner message changes the outer input completely, and `0x36` vs. `0x5c` ensures the two compression keys differ in half their bits.

### 2.3 Constant-Time Comparison and Timing Side-Channels

Standard equality (`a == b`) short-circuits on the first differing byte. Over a fast local bus or across thousands of statistically averaged network requests, an attacker can guess a 32-byte MAC one byte at a time by measuring which prefix triggers a slightly longer comparison loop.

```python
if len(a) != len(b):
    return False
diff = 0
for x, y in zip(a, b):
    diff |= x ^ y
return diff == 0
```

Every byte in `zip(a, b)` is XORed and OR-accumulated into `diff`, so the loop performs identical work regardless of which byte differs. Checking `len(a) != len(b)` up front is safe when comparing fixed-size digests or public-length tokens, because lengths are not secret. *(In production Python, always call `hmac.compare_digest` instead of a pure-Python loop, because C-level execution avoids interpreter bytecode and garbage-collector jitter.)*

### 2.4 Salted Password KDFs (PBKDF2) & Signed Tokens

Fast hashes are optimized for throughput, which is the exact opposite of what password storage needs:

| Primitive | Salt | Work Factor | Memory-Hard? | Intended Role |
|---|---|---|---|---|
| Bare `SHA-256` | None | 1 pass | No | Data integrity only — **never passwords** |
| `PBKDF2-HMAC-SHA256` | 16-byte random | `100,000+` iterations | No (CPU-hard) | Password storage when FIPS/stdlib-only required |
| `Argon2id` / `scrypt` | 16-byte random | Time + RAM cost | **Yes** | Modern password-hashing default (defeats ASICs/GPUs) |

A unique `16`-byte random salt (`secrets.token_bytes(16)`) ensures two users with the same password produce completely different digests and defeats precomputed rainbow tables. Storing parameters alongside the output in a self-describing string—`pbkdf2_sha256$<iterations>$<salt_hex>$<dk_hex>`—allows future cost upgrades without invalidating existing users.

For stateless bearer tokens (`<b64_payload>.<b64_sig>`), `sign_token` embeds an `"exp"` timestamp, serializes the JSON deterministically (`sort_keys=True`, compact separators), base64url-encodes without `=` padding, and signs the encoded payload bytes with `hmac_sha256`. `verify_token` recomputes the MAC, checks it with `constant_time_compare`, and enforces `exp > now` before trusting any claim.

### 2.5 Failure Modes & Edge Cases

- **Key truncation bug in HMAC:** Keys longer than 64 bytes **must** be hashed (`sha256(key)`), never sliced to `key[:64]`; otherwise bytes past index 64 are silently ignored. Empty (`b""`) and exact 64-byte keys must also work cleanly.
- **Malformed stored password hashes:** `verify_password` lies on an untrusted or corrupted input boundary. Missing `$` fields, unknown algorithms, `iterations <= 0`, or invalid hex strings must return `False` cleanly rather than raising `ValueError`.
- **Expiration boundary & token tampering:** A token with `exp == now` is already expired (`exp > now` is required). `verify_token` must return `None`—never raise—on bad base64url padding, extra `.` segments (`"a.b.c"`), non-UTF8/non-JSON payloads, or missing/non-numeric `"exp"` claims.
- **Predictable randomness:** Never generate salts or signing keys with `random.random()` or timestamps; always use `secrets`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 08-01
```

Open `work/08-01/crypto_primitives.py` and implement **without** using `hmac.new` or `hmac.compare_digest`:

1. `constant_time_compare(a: bytes, b: bytes) -> bool` — return `False` on length mismatch; otherwise XOR-accumulate every byte pair and return `diff == 0`.
2. `hmac_sha256(key: bytes, message: bytes) -> bytes` — RFC 2104 HMAC via `hashlib.sha256` with 64-byte key normalization (`> 64` hashed, then zero-padded) and `0x36` / `0x5c` pads.
3. `hash_password(password: str, iterations: int = 100_000, salt: bytes | None = None) -> str` — default to a 16-byte `secrets.token_bytes(16)` salt, derive a 32-byte key via `hashlib.pbkdf2_hmac("sha256", ..., dklen=32)`, and return `"pbkdf2_sha256$<iterations>$<salt_hex>$<dk_hex>"`.
4. `verify_password(password: str, stored_hash: str) -> bool` — parse the 4-part `$`-delimited string, check `algo == "pbkdf2_sha256"` and `iterations > 0`, and compare via `constant_time_compare` (return `False` on malformed input, never raise).
5. `sign_token(payload: dict[str, Any], secret: bytes, ttl_seconds: int = 3600, now: int | None = None) -> str` — copy `payload`, add `"exp": now_ts + ttl_seconds`, serialize compact sorted JSON, base64url-encode without `=`, and sign with `hmac_sha256` as `"<b64_payload>.<b64_sig>"`.
6. `verify_token(token: str, secret: bytes, now: int | None = None) -> dict[str, Any] | None` — split into two parts, verify HMAC via `constant_time_compare`, decode JSON, enforce `exp > now_ts`, and return the `dict` or `None`.

Run the automated test suite:
```bash
./learn test 08-01
```

---

## 4. Further Reading

- [Cryptography "Don't Roll Your Own" Decision Table](../../../guides/crypto-decision-table.md)
- [Paper Distillation: Keying Hash Functions for Message Authentication (HMAC)](../../../papers/hmac.md) — Bellare, Canetti & Krawczyk (CRYPTO 1996).
- **RFC 2104** & **RFC 4231** — *HMAC: Keyed-Hashing for Message Authentication* and official SHA-256 test vectors.
- **RFC 8018** — *PKCS #5: Password-Based Cryptography Specification Version 2.1* (PBKDF2).
- Python standard library: [`secrets`](https://docs.python.org/3/library/secrets.html) and [`hmac.compare_digest`](https://docs.python.org/3/library/hmac.html#hmac.compare_digest).
