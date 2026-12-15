# Lesson 08-05: AuthN/AuthZ at Scale: OAuth2, JWT Pitfalls & Mini Zanzibar (ReBAC)

**Track:** `08-cryptography-security` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min

> Reference: RFC 7519 (JWT), RFC 7636 (PKCE), and Google's *Zanzibar: Google's Consistent, Global Authorization System* paper.

---

## 1. Why This Matters

Authentication answers *who you are*; authorization answers *what you may do*. Both break in production not through weak math but through protocol misuse:

- **JWT algorithm confusion:** a verifier that trusts the token's `alg` header can be tricked into accepting `alg=none` (no signature) or an RS256 token verified with the RSA *public* key as an HMAC secret (key confusion) — full impersonation.
- **OAuth2 code interception:** in public clients (mobile/SPAs) the authorization `code` travels through the browser/OS, where it can be stolen and redeemed by an attacker. PKCE binds the code to a secret the thief never had.
- **Authorization at Google scale:** permission checks are usually graph reachability problems ("is alice a member of a group that can view this doc?") that must stay consistent under concurrent writes — the problem Zanzibar solves with relationship tuples and zookies.

This lesson implements all three mechanisms with stdlib-only Python: an HS256 JWT signer/verifier with algorithm pinning, PKCE (RFC 7636), and a versioned mini-Zanzibar.

---

## 2. Core Mental Model

### OAuth2 + PKCE flow (authorization code grant)

```text
  Client (public)                    Authorization Server           Resource
      |   1. verifier = random        |                                |
      |      challenge = S256(verifier)|                               |
      |--- 2. authorize?response_type=code&code_challenge=challenge ->|
      |<-- 3. code ----------------------------------------------------|
      |--- 4. token request: code + verifier ------------------------>|
      |                                  (server checks S256(verifier) |
      |                                   == challenge from step 2)     |
      |<-- 5. access_token (JWT) --------------------------------------|
      |--- 6. call API with token ------------------------------------>|
```

Only a client holding the original `verifier` can redeem the `code`, so an intercepted code is useless on its own. `plain` challenge mode exists in RFC 7636 but provides no protection against a network observer — always prefer `S256`.

### JWT: pin the algorithm *before* the signature

```text
  token = b64(header) "." b64(payload) "." b64(signature)
          header = {"alg":"HS256","typ":"JWT"}
          signature = HMAC-SHA256(secret, b64(header) "." b64(payload))

  verify:  1. split into exactly 3 parts, decode JSON objects   -> Malformed
           2. header.alg in pinned allowlist?                   -> AlgorithmNotAllowed
           3. hmac.compare_digest(expected, actual)             -> InvalidSignature
           4. exp > now-leeway, nbf <= now+leeway,              -> Expired / Immature /
              aud contains expected, iss == expected               InvalidClaim
```

Step 2 must precede step 3: claims and signatures are attacker-controlled until the signature passes, and trusting an attacker-chosen `alg` (`none`, or `RS256` against an HMAC key) is exactly the confusion attack. Compare signatures with `hmac.compare_digest`, never `==` (Lesson 08-01). Check `aud`/`iss` explicitly: a validly-signed token minted for another service/issuer is not valid *for you*.

### Zanzibar: permissions as a versioned tuple graph

Everything is a tuple `(object, relation, subject)`, written `object#relation@subject`. A check asks whether `user` reaches `object` under `relation`, following userset edges (`group:eng#member` = "whoever is a member of `group:eng`") recursively:

```text
                 "doc:1#viewer@group:all#member"
   doc:1.viewer ───────────────────────────────▶ group:all.member
                                                      │ group:all#member@group:eng#member
                                                      ▼
   alice ── "group:eng#member@alice" ────────▶ group:eng.member
   bob   ✗ (no path)        anyone ── "doc:2#viewer@*" ──▶ doc:2.viewer (wildcard)
```

Rules: (a) a direct tuple `obj#rel@user` grants; (b) subject `"*"` grants any user; (c) a userset subject `"<obj>#<rel>"` grants iff a recursive check on that object/relation succeeds — nested groups fall out naturally, and a **visited set** of `(object, relation)` pairs makes cycles terminate with deny. Zanzibar adds a *rewrite* layer in production (union, tuple-to-userset, etc.); here the three rules above are the rewrite.

**Snapshots / zookies:** every write/delete bumps a version counter, and each tuple is active at version *v* iff its latest event at version `<= v` is a write. `check(..., at_version=snap)` reads the graph exactly as of `snap` — this prevents the *new enemy* problem, where a reader with a stale snapshot suddenly sees a grant (e.g. to an attacker) written after their snapshot. Real Zanzibar propagates zookie tokens so clients can demand a read at least as fresh as their last write; here we just pass the version explicitly.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 08-05
```

Open `work/08-05/authz.py` and implement (stdlib only, Python 3.9+):

**base64url helpers**
1. `b64url_encode(data: bytes) -> str` — URL-safe, padding stripped.
2. `b64url_decode(s: str) -> bytes` — restore padding, raise `ValueError` on invalid input.

**JWT (HS256 only)** — exceptions `JWTError` with subclasses `MalformedTokenError`, `AlgorithmNotAllowedError`, `InvalidSignatureError`, `ExpiredTokenError`, `ImmatureTokenError`, `InvalidClaimError`.
3. `sign_jwt(claims, secret, extra_headers=None) -> str` — header `{"alg":"HS256","typ":"JWT"}` merged with `extra_headers` (which may override `alg` for forgery tests; signing stays HMAC-SHA256), compact `a.b.c` serialization.
4. `verify_jwt(token, secret, *, algorithms=("HS256",), audience=None, issuer=None, now=None, leeway=0) -> dict` — exactly 3 parts else `MalformedTokenError`; `alg` pinned against `algorithms` **before** the signature check (`none`/`RS256` → `AlgorithmNotAllowedError` under the default pin); constant-time signature compare → `InvalidSignatureError`; then `exp` (must be `> now-leeway`, `now` defaults to `time.time()`), `nbf` (must be `<= now+leeway`), `aud` (str or list must contain `audience` when given), `iss` (must equal `issuer` when given) → the named claim errors. Return the claims dict.

**PKCE (RFC 7636)**
5. `generate_code_verifier() -> str` — 43–128 chars from the unreserved set (e.g. `secrets.token_urlsafe(48)` sliced to 64 chars).
6. `code_challenge(verifier, method="S256") -> str` — `S256`: `b64url(sha256(verifier))`; `"plain"`: the verifier itself; unknown method → `ValueError`.
7. `verify_pkce(verifier, challenge, method="S256") -> bool` — constant-time comparison of computed vs. expected challenge.

**Mini Zanzibar**
8. `@dataclass(frozen=True) Tuple(object, relation, subject)` — subject is a user id, `"*"`, or a userset `"<object>#<relation>"`.
9. `Zanzibar` — version counter starts at 0. `write_tuple(obj, relation, subject) -> int` increments and returns the new version (tuple active from that version). `delete_tuple(obj, relation, subject) -> bool` marks the tuple deleted at a new version and returns `True`, or returns `False` (no version bump) if not currently active. `snapshot() -> int` returns the current version. `check(obj, relation, subject_user, at_version=None) -> bool` evaluates tuples active at `at_version` (default: head) using the direct/wildcard/userset rules above, recursing into usersets with a visited set so group cycles terminate.

Run the automated test suite:

```bash
./learn test 08-05
```

---

## 4. Further Reading

- RFC 7519, *JSON Web Token (JWT)*, and RFC 7515, *JSON Web Signature (JWS)* — the `alg`/`exp`/`nbf`/`aud`/`iss` claims and why algorithm pinning matters.
- RFC 7636, *Proof Key for Code Exchange by OAuth Public Clients (PKCE)* — Appendix B has the test vector used in the test suite.
- RFC 6749, *The OAuth 2.0 Authorization Framework* — the authorization-code flow PKCE hardens.
- Pang et al., *Zanzibar: Google's Consistent, Global Authorization System*, USENIX ATC 2019 — tuples, rewrites, zookies, and the new-enemy problem.
