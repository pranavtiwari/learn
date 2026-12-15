# Lesson 08-03: Public-Key Crypto, Diffie-Hellman & Merkle Proofs

**Track:** `08-cryptography-security` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min

---

## 1. Why This Matters

Symmetric AEAD (`08-02`) assumes both parties already share a secret key. How do two strangers agree on a shared secret over an untrusted network, verify identities without sharing private keys, and prove that a single transaction or certificate log entry belongs to a 10-million-item dataset using only $O(\log N)$ hashes?

Three primitives power almost every modern protocol (TLS 1.3, Signal, SSH, Git, Certificate Transparency):
1. **Diffie-Hellman Key Agreement:** Establish a shared secret over an eavesdropped channel.
2. **Digital Signatures (Schnorr / Ed25519):** Prove message authenticity with a public key.
3. **Merkle Inclusion Proofs:** Cryptographic membership proofs with $O(\log N)$ proof size.

---

## 2. Core Mental Model

### Diffie-Hellman & Validation Pitfalls
Given a 2048-bit safe prime $p = 2q + 1$ (RFC 3526 Group 14) and generator $g = 2$:
- Alice picks secret $a$ and sends $A = g^a \bmod p$. Bob picks secret $b$ and sends $B = g^b \bmod p$.
- Both compute $S = B^a \bmod p = A^b \bmod p = g^{ab} \bmod p$, then hash $S$ (fixed-width big-endian bytes) with SHA-256 to get a uniform 256-bit key.
- **Critical Validation:** Always reject trivial/small-subgroup peer keys (`peer_public <= 1` or `peer_public >= p - 1`)—otherwise an active attacker can send `1` or `p - 1` and force your shared secret to a predictable constant!

### Deterministic Schnorr Signatures (The Math Behind Ed25519)
Modern `Ed25519` is simply a **deterministic Schnorr signature** instantiated on the twisted Edwards curve Curve25519 instead of $\mathbb{Z}_p^*$. In the prime-order subgroup of order $q = (p-1)/2$:
- Keypair: secret $x \in [1, q - 1]$, public $y = g^x \bmod p$.
- Sign: derive deterministic nonce $k \in [1, q - 1]$ by hashing `(private_key, message)` (eliminating catastrophic ECDSA random-nonce reuse bugs!), compute commitment $R = g^k \bmod p$, challenge $e = H(R \parallel y \parallel m) \bmod q$, and response $s = (k + e \cdot x) \bmod q$. Signature is $(R, s)$.
- Verify: check $1 < R < p$, $0 \le s < q$, and:
  $$g^s \equiv R \cdot y^e \pmod p$$

### Domain-Separated Merkle Trees (RFC 6962)
If leaf hashes and internal node hashes use the exact same `SHA256(data)`, an attacker can pass `left_hash || right_hash` as a forged "leaf" and reuse a truncated proof (**second-preimage attack**)! Prefix leaves with `0x00` and internal nodes with `0x01`:
- Leaf: $\text{SHA256}(\text{0x00} \parallel \text{data})$
- Internal node: $\text{SHA256}(\text{0x01} \parallel \text{left} \parallel \text{right})$

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 08-03
```

Open `work/08-03/pubkey_merkle.py` (which provides RFC 3526 Group 14 `DH_P`, `DH_Q`, `DH_G`) and implement:
1. `dh_generate_keypair(p=DH_P, g=DH_G) -> tuple[int, int]` and `dh_shared_secret(private_key, peer_public, p=DH_P) -> bytes`
2. `schnorr_keygen(p=DH_P, q=DH_Q, g=DH_G) -> tuple[int, int]`, `schnorr_sign(...) -> tuple[int, int]`, and `schnorr_verify(...) -> bool`
3. `merkle_leaf_hash(data: bytes) -> bytes` and `merkle_node_hash(left: bytes, right: bytes) -> bytes`
4. `MerkleTree(leaves)` (`root` property and `proof(index)`) + `verify_merkle_proof(leaf, proof, root) -> bool`

Run the automated test suite:
```bash
./learn test 08-03
```

---

## 4. Further Reading
- [Cryptography "Don't Roll Your Own" Decision Table](../../../guides/crypto-decision-table.md)
- RFC 3526 (MODP Diffie-Hellman Groups) & RFC 8032 (EdDSA / Ed25519)
- RFC 6962 (Certificate Transparency Merkle Hash Trees)
