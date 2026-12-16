# Lesson 08-07: Threat Modeling (STRIDE), Sandboxing & Supply Chain Security

**Track:** `08-cryptography-security` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min

> Reference: Reuse HMAC/digest primitives from `08-01`; apply them here as integrity and attestation machinery.

---

## 1. Why This Matters

Most production breaches are not broken ciphers — they are **unbounded trust**:

- A plugin/extension runs with the host's full filesystem, network, and subprocess rights, so one malicious package owns the machine. **Capability-based sandboxing** fixes this by handing code only least-privilege tokens (the pattern behind browser-era plugin systems, mobile permission models, and build runners).
- A dependency is swapped in transit or a build artifact is replaced after release, and nothing notices. **Lockfiles with digests** and **signed provenance (SLSA)** make tampering detectable: verify *what bytes*, built *by whom*, *from which materials*.
- Teams "threat model" in prose once a year and forget it. **STRIDE over a data-flow diagram (DFD)** turns architecture into a checklist an automated checker can re-run on every change, with mitigations tracked explicitly.

In this lesson you build all three mechanisms in one stdlib-only module and prove each denies what it should.

---

## 2. Core Mental Model

### 2.1 Capability sandbox — deny by default, prefixes not substrings

A plugin never touches the OS directly; it receives a `SandboxContext` whose every operation checks a frozen `Capabilities` value first (default: everything denied).

```text
 plugin code
     |
     v
 +-------------------+        Capabilities (frozen, deny-by-default)
 |  SandboxContext   |  --->  filesystem_read/write : path prefixes
 |  read_file(path)  |        network + allowed_hosts (or None = any host)
 |  write_file(p, d) |        subprocess + allowed_commands (or None = any)
 |  fetch(url)       |        env : allowlisted variable names
 |  run_command(argv)|
 |  get_env(name)    |
 +-------------------+        PermissionDenied  on any failed check
     |
     +--> in-memory fs dict, injected fetcher, ctx.writes  (all simulated)
```

Prefix rule (exact, no substring or `..` tricks): both `prefix` and `path` must be non-empty absolute paths normalized with `posixpath.normpath`. Normalized prefix `p` allows normalized path `q` iff `q == p` or `q.startswith(p + "/")`; normalized prefix `"/"` allows every absolute path. So `"/data"` allows `"/data"` and `"/data/file.txt"` (and `"/data/sub/../file.txt"`), while denying `"/data-evil/x"`, `"/data/../other"`, and relative or empty paths. Permission is checked *before* existence: a denied read raises `PermissionDenied` even if the file is missing; an allowed-but-missing read raises `FileNotFoundError`.

Simulation & isolation caveats (documented in code, do not "fix" by doing real I/O): `fetch` restricts URLs to `http`/`https` schemes with a hostname (comparing `allowed_hosts` case-insensitively) and returns the injected fetcher's bytes or `b""`; `run_command` rejects bare `str`/`bytes` with `TypeError` and returns `tuple(argv)` without spawning a process; reads/writes hit an in-memory dict. Furthermore, a pure-Python `SandboxContext` is an API-level capability wrapper for demonstrating least-privilege checks, **not** a true OS isolation boundary — untrusted Python running in-process can bypass wrappers via builtins, `ctypes`, or `sys.modules` unless isolated in a separate process/container/seccomp/Wasm sandbox.

### 2.2 Supply chain — lockfile digests and signed provenance

A lockfile pins each package to `"sha256-<64 lowercase hex>"`. Verification produces sorted error strings, at most one per package, checked in order: `missing:<pkg>`, then `malformed-integrity:<pkg>` (not `"sha256-"` + 64 lowercase hex characters), then `digest-mismatch:<pkg>`; artifacts absent from the lockfile yield `unlocked:<name>`. Empty list = OK.

SLSA-style provenance (`build_provenance`) records subject name+digest, builder id, and materials (URI + digest, sorted by URI) in a simplified SLSA v0.2 in-toto-style statement (`_type: https://slsa.dev/provenance/v0.2`). `canonical_json` (sorted keys, compact separators) makes the bytes deterministic, so `sign_attestation` can emit `b64url(canonical_json) + "." + hmac_sha256_hex(key, canonical_json)` and `verify_attestation` can validate strict base64url characters (`^[A-Za-z0-9_-]+$`), recompute HMAC, and `compare_digest` before JSON parsing. **SLSA v0.2 / in-toto caveat:** this model flattens `builder`/`invocation`/`materials` at top level alongside `_type`/`subject` instead of wrapping a separate `predicate` inside an in-toto Statement + DSSE envelope (and SLSA v1.0 restructures these under `buildDefinition`/`runDetails`); HMAC is likewise a *stand-in* for an asymmetric builder signature (Sigstore/cosign in production). `verify_provenance` rejects invalid `_type`, missing/empty `subject` lists, entries with empty `name`/`uri` or digest, and checks subject/material digests against actual artifact bytes (`subject-missing/-mismatch`, `material-missing/-mismatch`, sorted).

### 2.3 STRIDE per element/flow over a DFD

Draw components (`external`, `api`, `service`, `store`, `db`, `log`, `admin`, ...), directed data flows, and trust boundaries (sets of components). Then apply one question per STRIDE category to every element/flow:

```text
                 trust boundary "dmz"          trust boundary "internal"
            ┌───────────────────────┐   ┌──────────────────────────────────┐
 internet   │                       │   │                                  │
 (external)─┼──(0)──▶ edge (api) ───┼──▶│ core (service) ──(2)──▶ store(db)│
            │        ▲               │(1)│   │   │                          │
            └────────┼───────────────┘   │   │(3) └────▶ audit (log)       │
                     │(4) credential     │   └─────▶ console (admin) ◀──(5)┘
                     └──── store ────────┘                    ▲
                                          internet ───(6)─────┘ store
 Spoofing:    source outside B, dest inside B (per flow+boundary)
 Tampering:   dest store/db/log reached across a boundary
 Repudiation: api/service with incoming flow, no outgoing flow to a log
 Info Disc.:  inside→outside flow whose data names secret/password/token/credential
 DoS:         external → api (public unauthenticated surface)
 EoP:         non-admin → admin
```

Precise checker rules implemented by `stride_threats` (deterministic order: STRIDE category order, then `flow_index` with `None` first, then element, then description; `element` is the flow's **destination** for flow-based categories and the component itself for Repudiation; `flow_index` is the index into `Architecture.flows`, `None` for Repudiation):

- **Spoofing:** for each flow and boundary B with source ∉ B, dest ∈ B — one threat per (flow, boundary).
- **Tampering:** dest kind ∈ {`store`, `db`, `log`} and the flow crosses a boundary (some boundary contains exactly one of source/dest).
- **Repudiation:** component kind ∈ {`api`, `service`} with ≥1 incoming flow and no outgoing flow to a `log` component.
- **Information Disclosure:** source inside some boundary, dest outside it, and `data` contains any of `secret`, `password`, `token`, `credential` (case-insensitive) — one per flow.
- **Denial of Service:** dest kind `api` and source kind `external` — one per flow.
- **Elevation of Privilege:** dest kind `admin` and source kind ≠ `admin` — one per flow.

`unmitigated_threats(threats, mitigations)` keeps threats whose `(category, element)` is not a key in the mitigation mapping (key → free-form mitigation note), preserving order.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 08-07
```

Open `work/08-07/supplychain.py` and implement (stdlib only; `hashlib`/`hmac`/`json`/`base64`/`urllib.parse`):

1. **Capabilities/sandbox:** `PermissionDenied(PermissionError)`; frozen `Capabilities` with fields/defaults exactly as in the starter; `SandboxContext` methods `read_file`/`write_file` (prefix rule above, permission-before-existence, writes recorded in `ctx.writes`), `fetch` (needs `network`, host from `urlparse` must be in `allowed_hosts` when it is not `None`, injected fetcher or `b""`), `run_command` (needs `subprocess`, `argv[0]` allowlist when not `None`, empty argv denied, returns `tuple(argv)`), `get_env` (allowlist only, else `PermissionDenied`; returns `os.environ.get(name, "")`); and `run_plugin(fn, capabilities, fs=None, fetcher=None) -> (result, writes_copy)` propagating plugin exceptions.
2. **Lockfile:** `sha256_digest(data)` hex; `verify_lockfile(lockfile, artifacts)` with the sorted error strings and precedence in §2.2.
3. **Attestation:** `AttestationError(ValueError)`; `build_provenance` producing exactly `{"_type": "https://slsa.dev/provenance/v0.2", "subject": [{"name": ..., "digest": {"sha256": ...}}], "builder": {"id": ...}, "invocation": {"configSource": {}, "parameters": {}}, "materials": [{"uri": ..., "digest": {"sha256": ...}}, ...sorted by uri...]}`; `canonical_json`; `sign_attestation`/`verify_attestation` (`AttestationError` on malformed/tampered/wrong-key, `hmac.compare_digest` for the check); `verify_provenance` with `subject-`/`material-` missing/mismatch strings.
4. **STRIDE:** `Component`, `DataFlow`, `Architecture` (validates flow endpoints and boundary members exist, `ValueError`; `kind_of` helper on the architecture and at module level), frozen `Threat(category, element, flow_index, description)`, `stride_threats` per the rules in §2.3, and `unmitigated_threats` filtering on `(category, element)`.

Run the automated test suite:

```bash
./learn test 08-07
./learn test 08-07 --solution   # reference implementation
```

---

## 4. Further Reading

- Microsoft Threat Modeling documentation — STRIDE per element and per interaction, and the data-flow-diagram method.
- SLSA (Supply-chain Levels for Software Artifacts) specification — provenance envelope, builder/materials model, and levels beyond this v0.2 subset.
- "Capability-based security" (e.g. Miller, *Robust composition: towards a unified approach to access control and concurrency control*; and the seL4 / Capsicum capability literature) — least-privilege tokens as unforgeable references.
- Sigstore/cosign documentation — how production provenance replaces this lesson's HMAC stand-in with asymmetric, transparency-logged signatures.
