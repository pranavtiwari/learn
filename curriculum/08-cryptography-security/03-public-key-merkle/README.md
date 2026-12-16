# Lesson 08-03: Public-Key Crypto, Diffie-Hellman & Merkle Proofs

**Track:** `08-cryptography-security` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min

---

## 1. Why This Matters

Symmetric AEAD (`08-02`) protects data once both endpoints share a key—but at internet scale, browsers and APIs cannot meet beforehand to swap secrets. **Diffie–Hellman (DH)** solves key establishment over public channels, while **digital signatures** prove authorship using only a public key. Meanwhile, transparency logs and registries need a compact way to prove one record belongs to millions of entries without downloading everything: **Merkle inclusion proofs** shrink verification from $O(N)$ data to $O(\log N)$ hashes.

Bugs in these primitives are unforgiving. Accepting unvalidated DH peer keys (`0`, `1`, `p - 1`, or small-subgroup points) collapses the shared secret to a trivial constant. Reusing or biasing a signature nonce $k$ leaked Sony's PlayStation 3 ECDSA root key in 2010 and drained Bitcoin wallets. And omitting domain separation in Merkle trees allows **second-preimage forgery**, where an attacker passes concatenated child hashes as a forged leaf.

Implementing RFC 3526 Group 14 Diffie–Hellman, deterministic Schnorr signatures (the math behind Ed25519), and RFC 6962 Merkle trees in Python exposes the exact validation checks that keep modern protocols safe.

---

## 2. Core Mental Model

### 2.1 Safe-Prime Diffie–Hellman & Peer Key Validation

In **RFC 3526 Group 14**, all arithmetic happens modulo a 2048-bit **safe prime** $p = 2q + 1$ (where $q = (p - 1)/2$ is also prime) with generator $g = 2$:

```text
  Alice (secret a)                            Bob (secret b)
  A = g^a mod p   ────── A (public) ──────►   validate 2 <= A <= p - 2
  validate 2 <= B <= p - 2  ◄── B (public) ── B = g^b mod p
  S = B^a mod p                               S = A^b mod p
  key = SHA256(fixed_256B(S))                 key = SHA256(fixed_256B(S))
```

Because $p - 1 = 2q$, the only subgroups of $\mathbb{Z}_p^*$ have orders $1, 2, q$, and $2q$. An active attacker who sends `peer_public = 1` forces $S = 1^a \equiv 1$; sending `p - 1` (order 2) forces $S \in \{1, p - 1\}$, giving the attacker a 50% chance to guess the key! Enforcing `2 <= peer_public <= p - 2` blocks trivial values, and encoding $S$ as a fixed 256-byte big-endian integer (`(p.bit_length() + 7) // 8`) before hashing with SHA-256 ensures leading zero bytes are never stripped and turns algebraic structure into a uniform 256-bit key. *(Note: unauthenticated DH still requires signatures to stop Man-in-the-Middle attacks—see Lesson `08-04`.)*

### 2.2 Deterministic Schnorr Signatures (The Math Behind Ed25519)

Modern **Ed25519** is a **deterministic Schnorr signature** over Curve25519; here we build the exact same construction in the prime-order subgroup of order $q$:

- **Keypair:** secret scalar $x \in [1, q - 1]$, public key $y = g^x \bmod p$.
- **Signing `(private_key, message)`:**
  1. Derive nonce $k \in [1, q - 1]$ **deterministically** from `(private_key, message)` (e.g., hashing a domain-separated encoding of `private_key` and `message` reduced mod $q$, retrying/offsetting if $0$). Why deterministic? If an attacker obtains two signatures $(R, s_1)$ and $(R, s_2)$ sharing the same $k$ and $R$, they recover $x$ trivially:
     $$s_1 - s_2 \equiv (e_1 - e_2)x \pmod q \implies x \equiv (s_1 - s_2)(e_1 - e_2)^{-1} \pmod q$$
  2. Compute commitment $R = g^k \bmod p$, fixed-width challenge $e = \text{SHA256}(R_{\text{be}} \parallel y_{\text{be}} \parallel \text{u64\_be}(|m|) \parallel m) \bmod q$, and response $s = (k + e \cdot x) \bmod q$. Return `(R, s)`.
- **Verification `(public_key, message, (R, s))`:**
  Check $1 < y < p$, $1 < R < p$, and $0 \le s < q$, recompute $e$, and verify:
  $$g^s \equiv R \cdot y^e \pmod p$$
  Correctness follows immediately: $g^s = g^{k + ex} = g^k \cdot (g^x)^e \equiv R \cdot y^e \pmod p$.

### 2.3 Domain-Separated Merkle Trees (RFC 6962)

A **Merkle tree** commits to an ordered list of leaves using $O(\log N)$ sibling hashes per inclusion proof:

```text
                    Root = H(0x01 || H_01 || H_23)
                        /                    \
         H_01 = H(0x01 || H_0 || H_1)    H_23 = H(0x01 || H_2 || H_3)
              /            \                  /            \
      H_0=H(0x00||a)  H_1=H(0x00||b)  H_2=H(0x00||c)  H_3=H(0x00||d)
```

- **Inclusion proof for leaf `1` (`b`):** walk bottom-up, emitting `[(H_0, 'L'), (H_23, 'R')]`, where `'L'`/`'R'` marks which side the **sibling** sits on.
- **Odd level count:** when a level has an odd number of nodes (`> 1`), duplicate the last node (`level.append(level[-1])`) before pairing so every internal level has pairs.
- **Verification:** start with `cur = merkle_leaf_hash(leaf)`, fold each `(sibling, side)` as `merkle_node_hash(sibling, cur)` for `'L'` or `merkle_node_hash(cur, sibling)` for `'R'`, and compare the final hash against `root` with `hmac.compare_digest`.

### 2.4 Why Domain Separation Defeats Second-Preimage Attacks

Suppose leaves and internal nodes both used bare `SHA256(data)`. Given the tree above, an attacker could supply the 64-byte string `forged_leaf = H_0 || H_1` along with the 1-element proof `[(H_23, 'R')]`. The verifier would compute `SHA256(H_0 || H_1) = H_01`, combine it with `H_23`, and accept `H_0 || H_1` as a valid leaf even though it was never in `[a, b, c, d]`! Prefixing leaves with `0x00` and internal nodes with `0x01` makes leaf hashes (`SHA256(0x00 || ...)`) and internal hashes (`SHA256(0x01 || ...)`) cryptographically disjoint, stopping second-preimage tree splicing completely.

### 2.5 Failure Modes & Edge Cases

- **Variable-length integer encoding:** Calling `x.to_bytes((x.bit_length() + 7) // 8, "big")` strips leading zero bytes whenever the high byte is `0x00`, causing intermittent hash mismatches. Always use fixed `byte_len = (p.bit_length() + 7) // 8` (`256` bytes for Group 14).
- **Unvalidated DH/Schnorr ranges:** Failing to reject `peer_public <= 1` or `>= p - 1`, or accepting `R == 1` in Schnorr, admits confinement and forgery attacks (`schnorr_verify` returns `False` on invalid ranges rather than raising).
- **Empty & single-leaf Merkle trees:** `MerkleTree([])` has `root == b""`, and `verify_merkle_proof(anything, [], b"")` must return `False`. A 1-leaf tree `[x]` has `root == merkle_leaf_hash(x)` and `proof(0) == []`.
- **Invalid leaf index or side tag:** `tree.proof(index)` must raise `IndexError` out of bounds, and `verify_merkle_proof` must reject side tags other than `'L'` or `'R'`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 08-03
```

Open `work/08-03/pubkey_merkle.py` (which provides RFC 3526 Group 14 `DH_P`, `DH_Q`, `DH_G`) and implement:

1. `dh_generate_keypair(p: int = DH_P, g: int = DH_G) -> tuple[int, int]` — sample a private exponent via `secrets` and compute `pow(g, priv, p)`.
2. `dh_shared_secret(private_key: int, peer_public: int, p: int = DH_P) -> bytes` — raise `ValueError` unless `2 <= peer_public <= p - 2`; compute `pow(peer_public, private_key, p)`, encode at fixed big-endian width, and return its `SHA-256` digest.
3. `schnorr_keygen(p: int = DH_P, q: int = DH_Q, g: int = DH_G) -> tuple[int, int]` — return `(private_x, public_y)` with `1 <= private_x < q` and `public_y = pow(g, private_x, p)`.
4. `schnorr_sign(private_key: int, message: bytes, p: int = DH_P, q: int = DH_Q, g: int = DH_G) -> tuple[int, int]` — derive deterministic nonce `k`, commitment `R`, length-framed challenge `e`, and `s = (k + e * private_key) % q`.
5. `schnorr_verify(public_key: int, message: bytes, signature: tuple[int, int], p: int = DH_P, q: int = DH_Q, g: int = DH_G) -> bool` — validate ranges and check `pow(g, s, p) == (R * pow(public_key, e, p)) % p`.
6. `merkle_leaf_hash(data: bytes) -> bytes` and `merkle_node_hash(left: bytes, right: bytes) -> bytes` — `SHA256(b"\x00" + data)` and `SHA256(b"\x01" + left + right)`.
7. `MerkleTree(leaves: Sequence[bytes])` — build levels (duplicating odd trailing nodes), expose `.root -> bytes` (`b""` if empty), and `.proof(index: int) -> list[tuple[bytes, str]]`.
8. `verify_merkle_proof(leaf: bytes, proof: Sequence[tuple[bytes, str]], root: bytes) -> bool` — fold `merkle_leaf_hash(leaf)` up the proof and compare against `root` in constant time.

Run the automated test suite:
```bash
./learn test 08-03
```

---

## 4. Further Reading

- [Cryptography "Don't Roll Your Own" Decision Table](../../../guides/crypto-decision-table.md)
- [Paper Distillation: New Directions in Cryptography](../../../papers/diffie-hellman.md) — Diffie & Hellman (IEEE 1976).
- **RFC 3526** — *More Modular Exponential (MODP) Diffie-Hellman groups for Internet Key Exchange (IKE)* (Group 14).
- **RFC 8032** — *Edwards-Curve Digital Signature Algorithm (EdDSA)* (deterministic Schnorr signatures on Curve25519).
- **RFC 6962** — *Certificate Transparency* (domain-separated `0x00`/`0x01` Merkle hash trees).
