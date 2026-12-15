# Paper Distillation: *New Directions in Cryptography*

**Authors:** Whitfield Diffie & Martin E. Hellman (*IEEE Transactions on Information Theory*, 1976) | **Difficulty:** L2 (Builder)  
**Paired Lessons:** [`08-03`](../curriculum/08-cryptography-security/03-public-key-merkle/README.md), [`08-02`](../curriculum/08-cryptography-security/02-symmetric-aead/README.md)

---

## 1. The Core Problem

For millennia, cryptography had a chicken-and-egg dilemma: to communicate securely over an untrusted wire, Alice and Bob first had to meet physically to share a secret key. At internet scale—connecting browsers to millions of servers they have never met—pre-sharing symmetric keys is impossible.

---

## 2. Key Mechanisms & Trade-offs

- **Trapdoor One-Way Functions & Public-Key Cryptography:**
  - Split keys into a **public key** (freely broadcast) and a **private key** (kept secret).
  - Enabled two revolutions in one paper: **key agreement** over public channels and **digital signatures** (proving authorship without sharing a signing key).
- **Diffie–Hellman Key Exchange (Modulo Prime $p$):**
  1. Public parameters: large prime $p$ and generator $g$.
  2. Alice picks secret $a$, sends $A = g^a \bmod p$. Bob picks secret $b$, sends $B = g^b \bmod p$.
  3. Both derive the exact same shared secret:
     $$S = B^a \bmod p = (g^b)^a \bmod p = g^{ab} \bmod p = A^b \bmod p$$
  - **Security Assumption (CDH / Discrete Log):** Computing $g^a \bmod p$ is fast (`O(log a)` via modular exponentiation); recovering $a$ from $(g, p, g^a \bmod p)$ is computationally infeasible for large groups (or elliptic curves like **X25519**!).
- **Ephemeral DH = Forward Secrecy:** Generating fresh random $(a, b)$ per TLS session means stealing a server's long-term key years later **cannot** decrypt past recorded traffic!

---

## 3. Production Failure Modes & Subtle Gotchas

- **Unauthenticated DH = Man-in-the-Middle (MitM):** Classic DH provides confidentiality against passive eavesdroppers, *not* authentication—an active attacker can intercept $A$ and $B$ and run separate exchanges with Alice and Bob unless ephemeral keys are **signed** (e.g., TLS 1.3 certificates + Ed25519).
- **Raw Shared Secret $\neq$ AEAD Key:** Never plug $S$ directly into AES-GCM; always pass $S$ through a key derivation function (**HKDF**) to extract uniform keys and bind session context!
- **Small Subgroup / Weak Primes:** Accepting unvalidated peer points or 512-bit primes (`Logjam`) breaks security silently.

---

## 4. Engineer's Takeaway
> Asymmetric math (**X25519 + signatures + HKDF**) bootstraps trust and forward-secret session keys over hostile networks so fast **symmetric AEAD** can encrypt the bulk data.
