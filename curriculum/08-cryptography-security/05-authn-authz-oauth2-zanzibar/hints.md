# Hints for 08-05: AuthN/AuthZ, OAuth2 PKCE & Mini Zanzibar

## Level 1 — JWT Verification Order & Algorithm Pinning

The verifier's step order is the security argument: (1) split into exactly 3 parts, (2) decode the header JSON, (3) check `header["alg"]` against your pinned allowlist — *before* touching the signature, (4) verify HMAC, (5) only then trust and check claims. Skipping step 3's position (or trusting `alg=none` / `RS256` labels) is the classic algorithm-confusion bypass. Signature comparison must use `hmac.compare_digest`. For base64url, strip `=` on encode and restore it with `"=" * (-len(s) % 4)` on decode.

## Level 2 — Claim Checks and PKCE Edge Cases

- `exp`: token is expired unless `exp > now - leeway`; `nbf`: immature unless `nbf <= now + leeway`. Inject `now` in tests so expiry tests are deterministic. Non-numeric `exp`/`nbf` is an `InvalidClaimError`.
- `aud` may be a single string *or* a list of strings — accept if the expected audience is equal to / contained in it; a missing `aud` when an audience is required fails. `iss` is exact string equality.
- PKCE `S256`: `b64url_encode(hashlib.sha256(verifier.encode("ascii")).digest())`. The RFC 7636 Appendix B vector (`dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk` → `E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM`) is your correctness oracle. Unknown challenge methods raise `ValueError`.

## Level 3 — Zanzibar Snapshot Semantics and Cycle Termination

Store history as events `(version, Tuple, active)` appended on each write/delete; a tuple is active at version `v` iff its latest event with version `<= v` is a write. `check` first materializes the active set at the requested version, then resolves: direct subject match → grant, subject `"*"` → grant, userset subject (contains `#`) → split it with `rsplit("#", 1)` and recurse on that object/relation. Keep a `visited` set of `(object, relation)` pairs across the recursion and return `False` when revisiting — that is what makes cyclic groups (`a#member` ↔ `b#member`) terminate and deny. `delete_tuple` on a tuple that is not currently active at head returns `False` without bumping the version.
