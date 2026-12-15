# Hints for 08-01: Hashing, HMAC, Constant-Time & Password KDFs

## Level 1 — Constant-Time Compare & HMAC Key Padding
For `hmac_sha256(key, message)`:
- SHA-256 has a block size of `64` bytes.
- If `len(key) > 64`, hash it first: `key = hashlib.sha256(key).digest()`.
- Right-pad with zeros: `key = key.ljust(64, b"\x00")`.
- Build `ipad = bytes(b ^ 0x36 for b in key)` and `opad = bytes(b ^ 0x5c for b in key)`.

## Level 2 — PBKDF2 Password Format
Split `stored_hash` on `"$"`. Expect 4 parts: `algo, iter_str, salt_hex, dk_hex`.
Check `algo == "pbkdf2_sha256"`, parse `int(iter_str)` (> 0), `bytes.fromhex(salt_hex)`, and `bytes.fromhex(dk_hex)`.
Wrap parsing in `try/except ValueError` so malformed hashes return `False` cleanly.
Compare the derived key with `constant_time_compare(derived, expected_dk)`.

## Level 3 — Base64url Signed Tokens
Use URL-safe base64 without `=` padding:
```python
def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

def _b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)
```
Sign the ASCII bytes of the encoded payload (`b64_payload.encode("ascii")`), NOT the raw JSON, or vice versa — as long as `sign_token` and `verify_token` verify the exact same byte sequence! Signing `b64_payload.encode("ascii")` is standard (like JWTs).
Check `"exp"` in `verify_token`: ensure `isinstance(exp, (int, float))` and `exp > now_ts`.
