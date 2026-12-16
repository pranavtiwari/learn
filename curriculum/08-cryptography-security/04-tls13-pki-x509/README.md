# Lesson 08-04: TLS 1.3 Handshake, PKI & X.509 Certificate Chains

**Track:** `08-cryptography-security` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

> Reference: RFC 8446 (TLS 1.3), RFC 5869 (HKDF), RFC 5280 (X.509), RFC 3526 Group 14 (`08-03`).

---

## 1. Why This Matters

TLS 1.3 protects nearly all web, API, and service-to-service traffic, yet decades of high-profile transport security failures—FREAK, Logjam, Apple's `goto fail`, DigiNotar's rogue wildcard certificates, and broken X.509 BasicConstraints checks—stemmed from subtle bugs in two places: **key derivation** and **certificate path validation**.

Two complementary architectures prevent active network attackers from eavesdropping or impersonating servers:

1. **The 3-stage HKDF key schedule** converts a single ephemeral `(EC)DHE` shared secret and a running handshake transcript hash into cryptographically isolated early, handshake, and application keys—and separate client/server directional keys—so compromising or tampering with one stage never exposes another.
2. **Asymmetric PKI certificate chains** allow a client with pre-installed CA public-key trust anchors to authenticate a server it has never seen before: the trust anchor's public key verifies an intermediate CA's signature, and the intermediate's embedded public key verifies the leaf certificate, without any verifier ever holding keys capable of forging upstream certificates.

Building the RFC 8446 key schedule, Group 14 Schnorr certificate verification, and full RFC 5280-style path validator exposes exactly how transcript tampering breaks `Finished` MACs and why seemingly minor validation omissions (inverted dates, CA cycles, missing `cert_sign` usage, or greedy `*.com` wildcards) silently collapse trust boundaries.

> **Simulation note:** The handshake's `(EC)DHE` shared secret is **injected** (no key exchange happens here), and the simplified ClientHello/ServerHello framing puts `0x0304` directly in the version bytes (real RFC 8446 puts `0x0303` as `legacy_version` and negotiates `0x0304` via `supported_versions`). CA signatures use genuine asymmetric Schnorr signatures over RFC 3526 Group 14 (`DH_P`, `DH_Q`, `DH_G` from `08-03`), not a symmetric MAC.

---

## 2. Core Mental Model

### 2.1 HKDF Extract-and-Expand (RFC 5869) & Domain-Separated Labels

Raw Diffie–Hellman shared secrets have algebraic structure rather than uniform bit entropy. **HKDF** splits key derivation into two clean stages:

- **`HKDF-Extract(salt, ikm)`:** concentrates input keying material into a uniform 32-byte pseudorandom key `PRK = HMAC-SHA256(salt, ikm)`. If `salt` is empty (`b""`), RFC 5869 specifies replacing it with 32 zero bytes (`b"\x00" * 32`).
- **`HKDF-Expand(prk, info, length)`:** expands `PRK` up to `255 * 32 = 8160` bytes by chaining `T(0) = b""` and `T(i) = HMAC-SHA256(prk, T(i-1) || info || bytes([i]))`, slicing to `length`.

TLS 1.3 never calls `HKDF-Expand` with raw strings—it wraps `info` in **`HKDF-Expand-Label`** (`uint16_be(length) || uint8(len(full_label)) || "tls13 " + label || uint8(len(context)) || context`) and defines `Derive-Secret(secret, label, transcript_hash)` as a 32-byte `HKDF-Expand-Label`. Changing `label`, `context`, or `length` yields completely independent outputs.

### 2.2 The 3-Stage TLS 1.3 Key Schedule & Transcript Binding

In a 1-RTT TLS 1.3 handshake, the client sends its ciphers and key share immediately in `ClientHello`, so the server derives handshake keys and responds with `ServerHello` plus an encrypted `Finished` MAC in one round trip:

```text
Client                                              Server
  |  ClientHello(random, ciphers, key_share)          |
  |-------------------------------------------------->|
  |                     ServerHello(random, cipher)   |
  |                     {Finished}  <== HMAC over     |
  |<--------------------------------------------------|    transcript_hash = SHA256(CH || SH)
  |
  0^32 ──► HKDF-Extract(0^32, 0^32) ──► early_secret
             └── derive("derived", SHA256("")) ──► derived1
                                                      │
  shared_secret ──────────────────────► HKDF-Extract(derived1, shared) ──► handshake_secret
                                          ├── derive("c hs traffic", TH) ──► client_traffic ──► key/iv
                                          ├── derive("s hs traffic", TH) ──► server_traffic ──► finished_key
                                          └── derive("derived", SHA256("")) ──► derived2
                                                                                  │
  0^32 ─────────────────────────────────────────────────────────────► HKDF-Extract(derived2, 0^32) ──► master_secret
                                                                        └── derive("c/s ap traffic", TH)
```

From a traffic secret, `key_iv` derives a 16-byte encryption key (`"key"`) and 12-byte IV (`"iv"`) with empty context `b""`. `Finished` derives `finished_key = HKDF-Expand-Label(server_traffic, "finished", b"", 32)` and computes `HMAC-SHA256(finished_key, transcript_hash)`. If an active MITM modifies even one bit of `ServerHello` (e.g., downgrading the cipher suite), the client computes a different `transcript_hash`, derives a different `server_traffic` and `finished_key`, and rejects `Finished` in constant time.

### 2.3 Asymmetric PKI Chains & Group 14 Schnorr Certificates

```text
Trust anchor (pre-installed)        trust_roots: {subject -> public_key}
        |                                     (cannot forge signatures!)
        v
   RootCA (self-signed, is_ca, cert_sign, public_key)
        | Schnorr-signs canonical certificate_body
        v
   InterCA (is_ca, cert_sign, public_key)
        | Schnorr-signs canonical certificate_body
        v
   leaf  (server_auth, public_key, SAN matches hostname)  <- presented by server
```

Unlike symmetric MACs, **asymmetric Schnorr signatures** ensure that possessing `trust_roots` lets a client verify certificates without ever being able to mint new ones. Each `Certificate` embeds its own `public_key` inside `certificate_body` (canonical sorted compact JSON with `"public_key": cert.public_key.hex()`, excluding `signature`) so an attacker cannot swap a certificate's key without invalidating its issuer signature. `schnorr_verify` enforces subgroup membership (`1 < pub < DH_P - 1` and `pow(pub, DH_Q, DH_P) == 1`) alongside `1 < R < DH_P - 1` and `0 <= s < DH_Q`.

### 2.4 Path Validation Rules & SAN Hostname Matching

`verify_chain` walks leaf → intermediates → trust root and collects ordered error codes:

| Check Category | Condition Checked | Error Code Emitted |
|---|---|---|
| **Validity window** | `not_before > not_after`; `now < not_before`; `now > not_after` | `invalid-validity:<subj>`, `not-yet-valid:<subj>`, `expired:<subj>` |
| **Signature** | Schnorr verify against `trust_roots[issuer]` or `issuer_cert.public_key` | `bad-signature:<subj>` |
| **Leaf usage** | `required_usage` (default `"server_auth"`) in `leaf.key_usage` | `missing-usage:<leaf>:<required_usage>` |
| **CA authority** | Every issuer cert must have `is_ca == True` and `"cert_sign"` usage | `not-ca:<subj>`, `missing-usage:<subj>:cert_sign` |
| **Chain termination** | Missing root, missing intermediate, issuer cycle, or `> 10` hops | `untrusted-root:<issuer>`, `broken-chain:<subj>`, `chain-cycle:<subj>`, `chain-too-long` |
| **SAN hostname** | Exact match or single-label wildcard `"*." + rest` (`"." in rest`) | `hostname-mismatch` |

Hostname matching rejects empty `hostname` or any `"*"` inside `hostname`, and forbids greedy wildcards like `"*.com"` or `"*."` by requiring at least one `.` in `rest` and matching **only one** leftmost DNS label (`api.example.com` matches `*.example.com`, while `a.b.example.com` does not).

### 2.5 Failure Modes & Edge Cases

- **`"derived"` context pitfall:** Stage transitions in the key schedule use `derive_secret(secret, "derived", SHA256(b""))`, **not** `b""`! Passing `b""` directly shifts every downstream handshake and master secret.
- **HKDF length bounds:** Both `hkdf_expand` and `hkdf_expand_label` must reject `length < 0` or `length > 8160` (`255 * 32`) with `ValueError`, while `length == 0` returns `b""`.
- **Cycle vs. length-limit interaction:** Track `visited_subjects` (seeded with `leaf.subject`) to catch `chain-cycle:<subject>` immediately, and stop without also appending `chain-too-long` when `broken-chain` or `chain-cycle` terminates the walk.
- **Key-binding omission:** Excluding `public_key` from `certificate_body` lets an attacker substitute their own key into a signed certificate without breaking the signature.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 08-04
```

Open `work/08-04/tls13.py` and implement in stdlib Python 3.9+:

1. **HKDF (RFC 5869):** `hkdf_extract(salt, ikm)` (empty salt → 32 zero bytes) and `hkdf_expand(prk, info, length)` (`0 <= length <= 8160`).
2. **TLS 1.3 Key Schedule:** `hkdf_expand_label(secret, label, context, length)`, `derive_secret(secret, label, transcript_hash)`, `traffic_secrets(shared_secret, transcript_hash)`, `application_traffic_secrets(shared_secret, transcript_hash)`, `key_iv(traffic_secret)`, `finished_mac(traffic_secret, transcript_hash)`, and `verify_finished(traffic_secret, transcript_hash, mac)`.
3. **Group 14 Schnorr Signatures:** `derive_public_key(secret) -> bytes` (256 bytes), `schnorr_sign(secret, msg) -> bytes` (512 bytes `R || s`), and `schnorr_verify(public_key, msg, sig) -> bool` using `DH_P`, `DH_Q`, `DH_G`.
4. **Certificates:** frozen `Certificate` dataclass, `certificate_body(cert)` (canonical sorted compact JSON including `public_key` hex and excluding `signature`), and `issue_certificate(..., issuer_secret, public_key=b"")`.
5. **Chain Verification & Handshake:** `verify_chain(leaf, intermediates, trust_roots, hostname, now, required_usage="server_auth") -> ChainResult`, `encode_client_hello(random32)`, `encode_server_hello(random32, cipher)`, and `simulate_handshake(client_random, server_random, shared_secret, tamper_server_hello=None) -> HandshakeResult`.

Run the automated test suite:
```bash
./learn test 08-04
```

---

## 4. Further Reading

- [Cryptography "Don't Roll Your Own" Decision Table](../../../guides/crypto-decision-table.md)
- [Paper Distillation: New Directions in Cryptography](../../../papers/diffie-hellman.md) — ephemeral key agreement and why signatures are required to defeat MitM.
- **RFC 8446** — *The Transport Layer Security (TLS) Protocol Version 1.3*: 1-RTT handshake, 3-stage HKDF key schedule (§7.1), transcript hashes and `Finished` (§4.4).
- **RFC 5869** — *HMAC-based Extract-and-Expand Key Derivation Function (HKDF)*: extract/expand construction and the 255-block length limit (§2.3).
- **RFC 5280** — *Internet X.509 Public Key Infrastructure Certificate and CRL Profile*: path validation, key usage, and SAN matching semantics.
- **RFC 3526** — *More Modular Exponential (MODP) Diffie-Hellman groups* (Group 14 2048-bit safe prime).
