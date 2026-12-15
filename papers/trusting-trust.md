# Paper Distillation: *Reflections on Trusting Trust*

**Author:** Ken Thompson (*ACM Turing Award Lecture / CACM*, 1984) | **Difficulty:** L2 (Builder)  
**Paired Lessons:** `08-07` (Threat Modeling & Supply Chain Security)

---

## 1. The Core Problem

Suppose you want to verify that a critical binary (like `sshd`, `sudo`, or a banking app) contains no backdoors. If you inspect every single line of its source code by hand and compile it from scratch yourself, **are you actually safe?**

Ken Thompson demonstrated in just three pages why the answer is **no**—revealing the deepest truth of **software supply-chain security**.

---

## 2. Key Mechanisms & Trade-offs

- **The Self-Reproducing Compiler Trojan (3 Stages):**
  1. **Quine:** Write a program that prints its own source code.
  2. **Targeted Backdoor:** Modify a C compiler's source so when it detects it is compiling `login`, it injects a backdoor password check—*even though the `login` source code is 100% clean*.
  3. **Self-Perpetuating Compiler:** Also teach the compiler to detect when it is compiling **the compiler itself**, and re-inject both trojans into the newly built compiler binary!
  4. **Delete the Trojan From Compiler Source:** Compile once with the infected binary, then revert the compiler's source code back to completely clean code.
  - Now **neither** `login.c` **nor** `compiler.c` contains a single suspicious line—yet every future binary compiled by that toolchain carries the hidden backdoor!
- **Modern Defenses:**
  - **Reproducible Builds:** Compiling clean source under two independent toolchains/environments must yield bit-for-bit identical binaries.
  - **Diverse Double-Compiling (David Wheeler):** Cross-verify a compiler by compiling it with a second completely independent compiler.
  - **Signed Provenance (SLSA / Sigstore) & Minimal Trusted Base:** Pin cryptographic digests (`sha256`), verify signatures, and audit build dependencies (`pip`/`npm`/`go.sum`).

---

## 3. Production Failure Modes & Subtle Gotchas

- **Blindly Running `curl | sh` or Unpinned CI Actions:** Compromising one transitive build dependency or GitHub Action tag injects arbitrary code into every artifact you ship.
- **Unverified Container Base Images:** Pulling `:latest` instead of pinned `@sha256:...` digests breaks immutability and invites upstream tampering.

---

## 4. Engineer's Takeaway
> You cannot trust code solely by reading its source: security depends on the **entire transitive chain** of compilers, package managers, CI runners, and build artifacts that produced the binary.
