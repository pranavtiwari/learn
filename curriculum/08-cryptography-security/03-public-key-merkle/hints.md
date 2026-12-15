# Hints for 08-03: Public-Key Crypto, Diffie-Hellman & Merkle Proofs

## Level 1 — Safe Diffie-Hellman Validation & Fixed-Width Encoding
In `dh_shared_secret(private_key, peer_public, p)`:
- Check `if peer_public < 2 or peer_public > p - 2: raise ValueError(...)`.
- Compute `shared = pow(peer_public, private_key, p)`.
- Encode `shared` using fixed big-endian width `byte_len = (p.bit_length() + 7) // 8`: `shared.to_bytes(byte_len, "big")`, then return `hashlib.sha256(...).digest()`.

## Level 2 — Deterministic Schnorr Signatures
Keep your challenge hash `e` canonical and unambiguous:
- Compute `y = pow(g, private_key, p)` inside `schnorr_sign` (and validate `1 < public_key < p` inside `schnorr_verify`).
- Encode `R`, `y`, and `len(message)` with fixed lengths (`byte_len = (p.bit_length() + 7) // 8`, `struct.pack(">Q", len(message))`) before hashing with SHA-256 and reducing `int.from_bytes(digest, "big") % q`.
- Verify in `schnorr_verify` that `1 < R < p` and `0 <= s < q`, then check `pow(g, s, p) == (R * pow(public_key, e, p)) % p`.

## Level 3 — Merkle Tree Proof Construction & Verification
When building `MerkleTree(leaves)`:
- If `leaves` is empty, `self._root = b""`.
- Otherwise start with `level = [merkle_leaf_hash(x) for x in leaves]` and store all levels `self._levels = [level]`.
- While `len(level) > 1`:
  - If `len(level)` is odd, append `level[-1]` (duplicate last node) so pairs align evenly.
  - Build `next_level = [merkle_node_hash(level[i], level[i + 1]) for i in range(0, len(level), 2)]`.
  - Append `next_level` and continue.
- For `proof(index)`: at each level before the root, pad odd level the same way, pick sibling at `idx ^ 1`, tag its side as `"R"` if `idx % 2 == 0` (sibling is on the right) or `"L"` if `idx % 2 == 1` (sibling is on the left), and advance `idx //= 2`.
- In `verify_merkle_proof`: start `cur = merkle_leaf_hash(leaf)`; for `(sib, side)` combine `merkle_node_hash(cur, sib)` when `side == "R"` or `merkle_node_hash(sib, cur)` when `side == "L"`; finally compare `hmac.compare_digest(cur, root)`.
