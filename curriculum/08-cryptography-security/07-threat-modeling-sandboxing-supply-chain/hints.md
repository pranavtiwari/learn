# Hints for 08-07: Threat Modeling (STRIDE), Sandboxing & Supply Chain Security

## Level 1 — Deny by Default & Prefixes Are Not Substrings
Every sandbox operation is a conjunction of checks: a global flag or allowlist, *then* the specific check, *then* the work. Default `Capabilities()` grants nothing, so each method should fail closed with `PermissionDenied`.
For paths, require non-empty absolute `prefix` and `path`, normalize both with `posixpath.normpath`, and check `norm_path == norm_prefix or norm_path.startswith(norm_prefix + "/")` (special-casing `norm_prefix == "/"`). That `+ "/"` plus `normpath` blocks both sibling tricks (`/data-evil/x`) and dotdot escapes (`/data/../other`). Check permission *before* existence so denied paths never leak whether a file exists.

## Level 2 — Lockfile Precedence, Canonical Bytes, STRIDE Per Category
Lockfile: at most one error per package — test missing artifact first, then `^sha256-[0-9a-f]{64}$`, then digest equality; afterwards add `unlocked:` for artifacts with no lock entry, and sort everything.
Attestation: sign the *canonical JSON bytes* (`sort_keys=True`, `separators=(",", ":")`), not a dict repr. Token is `b64url(raw) + "." + hex_hmac`; verification must validate strict base64url characters (`^[A-Za-z0-9_-]+$`), recompute over the decoded raw bytes, and use `hmac.compare_digest`, wrapping every decode/parse failure in `AttestationError`. `verify_provenance` must reject invalid `_type`, missing/empty `subject`, and entries with empty `name`/`uri` or digest rather than silently skipping them.
STRIDE: iterate flows once, applying each flow rule independently (a single flow can raise several categories), then do the one component-level rule (Repudiation). Sort by category rank, then flow index (`None` first), then element.

### STRIDE rule recap
- Spoofing: source outside boundary, dest inside — emit per (flow, boundary).
- Tampering: dest kind in {store, db, log} and exactly one endpoint inside some boundary.
- Information Disclosure: inside→outside with secret/password/token/credential in `data.lower()`.
- Denial of Service: external → api. Elevation of Privilege: non-admin → admin.

## Level 3 — Edge Cases That Decide Pass/Fail
- `allowed_hosts=None` means *any* host (network flag still required), but `fetch` must still require `http`/`https` schemes with a non-empty hostname; a non-`None` allowlist matches `urlparse(url).hostname` case-insensitively.
- `allowed_commands=None` means any `argv[0]`; empty argv is denied (never an `IndexError`), and bare `str`/`bytes` must be rejected with `TypeError` rather than iterated character-by-character. Both fetch and run_command are simulations — return the injected fetcher's bytes / `tuple(argv)`, do no real I/O.
- Repudiation needs *incoming* flow and *no* outgoing flow whose dest kind is `log` — an api that logs to a log component is clean.
- Tampering's "crossing" test is per-boundary XOR: both endpoints in the same boundary (or both in no boundary) never crosses, even if the dest is a db.
- In verify_attestation, check the signature over the raw decoded bytes *before* JSON-parsing, so a flipped payload byte surfaces as a signature error, not a parse error.
