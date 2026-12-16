# Hints for 08-04: TLS 1.3 Handshake, PKI & X.509 Certificate Chains

## Level 1 — Mental Model: A 3-Stage Key Schedule and an Asymmetric Chain

Think of the RFC 8446 key schedule as three chained `HKDF-Extract` stages separated by `derive_secret(..., "derived", SHA256(b""))`: Early Secret → Handshake Secret (injecting the shared secret) → Master Secret (injecting 32 zero bytes). Handshake and application secrets come from distinct PRKs (`handshake_secret` vs `master_secret`). For PKI, every cert carries its own `public_key` and is Schnorr-signed by its issuer's secret, so `trust_roots` only needs CA public keys — verifiers can check every link from leaf to root without ever holding a secret that could forge certs.

### Nudge
- `HKDF-Expand` allows at most `255 * 32 = 8160` bytes; check `0 <= length <= 8160` in both `hkdf_expand` and `hkdf_expand_label`.
- Every link in `leaf -> inter -> root` must be signature-checked: use `trust_roots[current.issuer]` when the issuer is a trust anchor, and `issuer_cert.public_key` when it is an intermediate.

## Level 2 — Algorithm and Edge-Case Guidance

### HKDF, labels, and Schnorr
- Extract: `HMAC(salt or 32 zero bytes, ikm)`. Expand: iterate `T = HMAC(prk, T_prev || info || byte(i))`, enforce `0 <= length <= 8160`.
- Expand-Label `info`: `len.to_bytes(2,"big") || bytes([len("tls13 "+label)]) || "tls13 "+label || bytes([len(context)]) || context`.
- Group 14 Schnorr: derive scalar `x in [1, DH_Q - 1]` deterministically from `secret`, `pub = pow(DH_G, x, DH_P)`, deterministic nonce `k in [1, DH_Q - 1]`, `R = pow(DH_G, k, DH_P)`, `e = SHA256("tls13-schnorr-chal" || R || pub || u64(len(msg)) || msg) % DH_Q`, `s = (k + e * x) % DH_Q`. Verify checks `1 < pub < DH_P - 1`, `pow(pub, DH_Q, DH_P) == 1`, `1 < R < DH_P - 1`, `0 <= s < DH_Q`, and `g^s == R * pub^e mod p`.

### Chain walk and SAN matching
- Check `cert.not_before > cert.not_after` (`invalid-validity:`) before `not-yet-valid:` / `expired:`.
- Track `visited_subjects = {leaf.subject}`. If an intermediate's subject is already in `visited_subjects`, append `chain-cycle:<subject>`, set `broken = True`, and `break`. Also set `broken = True` on `broken-chain:` so `chain-too-long` only fires when `not terminated and not broken`.
- SANs: reject empty `pattern` or `hostname`, reject `"*"` in `hostname`, and for `"*." + rest` require `"." in rest` and `"*" not in rest` before checking a single leftmost label.

## Level 3 — Concrete Pseudocode and Pitfalls

```text
early  = hkdf_extract(ZERO32, ZERO32)
hs     = hkdf_extract(derive_secret(early, "derived", SHA256(b"")), shared_secret)
master = hkdf_extract(derive_secret(hs, "derived", SHA256(b"")), ZERO32)

certificate_body(cert):  # public_key included as .hex(), signature excluded
  json.dumps({subject, issuer, san_dns: list, not_before, not_after,
              serial, is_ca, key_usage: sorted(...), public_key: hex},
             sort_keys=True, separators=(",", ":")) -> utf8

verify_chain loop:
  if current.issuer == current.subject: verify with trust_roots.get(current.subject); terminated = True; break
  anchor_pk = trust_roots.get(current.issuer)
  if anchor_pk is not None: verify current with anchor_pk
  elif issuer_cert is not None: verify current with issuer_cert.public_key
  if issuer_cert is None:
    if anchor_pk is not None: terminated = True
    else: append broken-chain; broken = True
    break
  if issuer_cert.subject in visited_subjects: append chain-cycle; broken = True; break
```

Pitfalls: using `b""` instead of `SHA256(b"")` as the context for `"derived"`; forgetting `public_key` in `certificate_body`; emitting both `broken-chain` and `chain-too-long`; matching `"*.com"` or `"*.example.com"` against `"*.example.com"`; forgetting that the simplified framing encodes `0x0304` directly whereas real TLS 1.3 sends `0x0303` as `legacy_version`.
