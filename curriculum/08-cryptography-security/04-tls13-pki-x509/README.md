# Lesson 08-04: TLS 1.3 Handshake, PKI & X.509 Certificate Chains

**Track:** `08-cryptography-security` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

> Reference: RFC 8446 (TLS 1.3), RFC 5869 (HKDF), RFC 5280 (X.509), RFC 3526 Group 14 (`08-03`).

---

## 1. Why This Matters

TLS protects most web traffic, and its security rests on two mechanisms built here:

- **The 3-stage HKDF key schedule** turns one ephemeral (EC)DHE shared secret into distinct handshake and master PRKs and separate client/server traffic keys, so a leak or mismatch in one stage or direction never exposes another.
- **Asymmetric certificate-chain validation** is what lets a client trust a server it has never met: a trusted root's public key verifies an intermediate's signature, and the intermediate's embedded public key verifies the leaf — without the client or intermediate ever holding a key that can forge upstream.

Errors in either half are fatal in production: a transcript-binding bug permits MITM/downgrade attacks, and a lax chain check (expired/inverted cert, wrong SAN, CA cycle, non-CA issuer, skipped intermediate signature) silently accepts impersonators.

> **Simulation note:** The handshake's `(EC)DHE` shared secret is **injected** (no key exchange happens here), and the simplified ClientHello/ServerHello framing puts `0x0304` directly in the version bytes (real RFC 8446 puts `0x0303` as `legacy_version` and negotiates `0x0304` via `supported_versions`). CA signatures use genuine asymmetric Schnorr signatures over RFC 3526 Group 14 (`DH_P`, `DH_Q`, `DH_G` from `08-03`), not a symmetric MAC.

---

## 2. Core Mental Model

### TLS 1.3 1-RTT flow and the RFC 8446 3-stage HKDF key schedule

The client sends key shares up front, so the server can answer in one round trip; everything after ServerHello is encrypted, and `Finished` MACs bind the whole transcript:

```text
Client                                              Server
  |  ClientHello(random, ciphers, key_share)          |
  |-------------------------------------------------->|
  |                     ServerHello(random, cipher)   |
  |                     {Finished}  <== MAC over      |
  |<--------------------------------------------------|    transcript hash
  |
  0^32 -> HKDF-Extract(0^32, 0^32) -> early_secret
             |-> derive("derived", SHA256("")) -> derived1
                                                     |
  shared_secret --------------------> HKDF-Extract(derived1, shared) -> handshake_secret
                                         |-> derive("c hs traffic", TH) -> client hs key/iv
                                         |-> derive("s hs traffic", TH) -> server hs key/iv
                                         |-> derive("derived", SHA256("")) -> derived2
                                                                               |
  0^32 -----------------------------------------> HKDF-Extract(derived2, 0^32) -> master_secret
                                                     |-> derive("c/s ap traffic", TH)
```

Each `derive` is `HKDF-Expand-Label(secret, label, transcript_hash, 32)`, where the label struct is `uint16 length || u8 len || "tls13 "+label || u8 len || context` (RFC 8446 §7.1). `HKDF-Expand` enforces `0 <= length <= 255 * 32` (8160 bytes). Because the server's `Finished` is HMAC'd (under a key derived from the *server* traffic secret) over `TH`, any MITM tampering with ServerHello changes the client's `TH` and traffic secrets, so verification fails.

### Asymmetric PKI chain of trust

```text
Trust anchor (pre-installed)        trust_roots: {subject -> public_key}
        |                                     (cannot forge signatures!)
        v
   RootCA (self-signed, is_ca, cert_sign, public_key)
        | Schnorr-signs
        v
   InterCA (is_ca, cert_sign, public_key)
        | Schnorr-signs
        v
   leaf  (server_auth, public_key, SAN matches hostname)  <- presented by server
```

`verify_chain` walks leaf → … → root among the supplied intermediates, verifying **every** link asymmetrically (against `trust_roots[current.issuer]` for anchors, or `issuer_cert.public_key` for intermediates) and tracking visited subjects to reject CA cycles. Error codes are appended in leaf-to-root order:

- validity window (`not_before <= now <= not_after`): `invalid-validity:<subject>` (when `not_before > not_after`), `not-yet-valid:<subject>`, `expired:<subject>`;
- signature: `bad-signature:<subject>`;
- issuer authority: `not-ca:<subject>`, `missing-usage:<subject>:cert_sign`, `missing-usage:<leaf>:<required_usage>` (default `server_auth`);
- termination: `untrusted-root:<issuer>`, `broken-chain:<subject>`, `chain-cycle:<subject>`, `chain-too-long` after 10 hops (`broken-chain` and `chain-cycle` stop immediately without also emitting `chain-too-long`).

Hostname is checked last against leaf SANs (`hostname-mismatch`): empty strings and `"*"` in `hostname` are rejected; wildcards must have `"*." + rest` with `>= 1` dot in `rest` (blocking `"*.com"` and `"*."`) and match exactly **one** left-most label.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 08-04
```

Open `work/08-04/tls13.py` and implement (stdlib only, Python 3.9+):

1. **HKDF (RFC 5869):** `hkdf_extract` (empty salt → 32 zero bytes), `hkdf_expand` (`0 <= length <= 8160`).
2. **TLS 1.3 key schedule:** `hkdf_expand_label` (`0 <= length <= 8160`), `derive_secret`, `traffic_secrets` (`early -> derived1 -> handshake_secret`), `application_traffic_secrets` (`handshake_secret -> derived2 -> master_secret`), `key_iv`, `finished_mac`, `verify_finished`.
3. **Schnorr signatures (RFC 3526 Group 14):** `DH_P`, `DH_Q`, `DH_G`, `derive_public_key(secret) -> bytes` (256 bytes), `schnorr_sign(secret, msg) -> bytes` (512 bytes `R || s`), `schnorr_verify(public_key, msg, sig) -> bool` (checking subgroup membership `1 < pub < DH_P - 1` and `pow(pub, DH_Q, DH_P) == 1`).
4. **Certificates:** frozen `Certificate(..., public_key: bytes = b"", signature: bytes = b"")`; `certificate_body` = canonical JSON including `"public_key": cert.public_key.hex()` and excluding `signature`; `issue_certificate(..., issuer_secret, public_key: bytes = b"")` Schnorr-signed by `issuer_secret`.
5. **Chain verification & handshake simulation:** `verify_chain` per §2 returning `ChainResult(ok, errors)`; `encode_client_hello`, `encode_server_hello`, and `simulate_handshake`.

Run the automated test suite:

```bash
./learn test 08-04
```

---

## 4. Further Reading

- **RFC 8446** — *The Transport Layer Security (TLS) Protocol Version 1.3*: 1-RTT handshake, 3-stage HKDF key schedule (§7.1), transcript hashes and Finished (§4.4).
- **RFC 5869** — *HMAC-based Extract-and-Expand Key Derivation Function (HKDF)*: extract/expand construction and the 255-block length limit (§2.3).
- **RFC 5280** — *Internet X.509 Public Key Infrastructure Certificate and CRL Profile*: certificate fields, key usage, path validation, and SAN semantics.
- **RFC 3526** — *More Modular Exponential (MODP) Diffie-Hellman groups*: Group 14 2048-bit safe prime used for Schnorr PKI signatures here.
