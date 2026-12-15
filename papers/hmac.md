# Paper Distillation: *Keying Hash Functions for Message Authentication (HMAC)*

**Authors:** Mihir Bellare, Ran Canetti & Hugo Krawczyk (*CRYPTO*, 1996) | **Difficulty:** L1 (Foundations)  
**Paired Lessons:** [`08-01`](../curriculum/08-cryptography-security/01-hashing-hmac-kdf/README.md)

---

## 1. The Core Problem

In the 1990s, engineers wanted a fast Message Authentication Code (MAC) from existing hash functions (`MD5`, `SHA-1`, later `SHA-256`) rather than block ciphers. Naive attempts like `H(key || msg)` and `H(msg || key)` both broke:
- **`H(key || msg)` fails via Length Extension:** Because Merkle–Damgård hashes output their internal chaining state, anyone seeing `SHA256(key || msg)` can compute `SHA256(key || msg || pad || extra)` without knowing `key`!
- **`H(msg || key)` fails on hash collisions:** Finding any collision `H(m1) == H(m2)` allows forging tags for `m2` whenever `m1` is signed.

---

## 2. Key Mechanisms & Trade-offs

- **The Nested HMAC Construction (`RFC 2104`):**
  $$\text{HMAC}(K, m) = H\big((K' \oplus \text{opad}) \parallel H((K' \oplus \text{ipad}) \parallel m)\big)$$
  - Normalize $K$ to the hash block size $B$ (`64` bytes for SHA-256): if $|K| > B$, set $K = H(K)$; then zero-pad to $B$ bytes ($K'$).
  - `ipad = 0x36` repeated $B$ times; `opad = 0x5c` repeated $B$ times (constants with large Hamming distance).
- **Why Nesting Neutralizes Length Extension:**
  - The attacker may try extending the inner hash, *but* the outer hash wraps it with an independent secret key derivation `(K' XOR opad)`, and the inner hash output hides inside the outer compression function!
- **Provable Reduction:** Even when underlying `MD5`/`SHA-1` collision resistance later broke, **HMAC-MD5 / HMAC-SHA1 remained secure** much longer because HMAC relies primarily on the weaker **PRF** assumption of the compression function.

---

## 3. Production Failure Modes & Subtle Gotchas

- **Non-Constant-Time Tag Verification:** Computing `HMAC` safely is useless if you compare tags with `==`—early-exit byte comparisons leak valid HMAC bytes over timing side-channels (`hmac.compare_digest` is mandatory).
- **Reusing a Bare Hash as an API Signature:** Legacy webhook schemes using `sha256(secret + body)` are trivially forged via length-extension attacks (`hashpumpy`).

---

## 4. Engineer's Takeaway
> Never invent ad-hoc `Hash(secret + message)` MACs: Merkle–Damgård hashes leak internal state via length extension, which is why **HMAC's double-nested key padding** exists.
