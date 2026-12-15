# Hints for 08-02: Symmetric Encryption, Padding Oracles & AEAD

## Level 1 — PKCS#7 & CBC Mode
In `pkcs7_pad`:
- Always add `1 <= pad_len <= block_size` bytes, where `pad_len = block_size - (len(data) % block_size)`. (If `len(data)` is already a multiple of `block_size`, append a full block of `bytes([block_size]) * block_size`.)

In `pkcs7_unpad`:
- Reject empty data or `len(data) % block_size != 0`.
- `pad_len = data[-1]`; verify `1 <= pad_len <= block_size` AND every byte in `data[-pad_len:]` equals `pad_len`.

## Level 2 — Padding Oracle Disambiguation Edge Case
When attacking byte `idx = block_size - 1` (the very last byte of a block) with target padding `0x01`:
- Suppose the real intermediate state happens to end in `0x02` at index `14`. Then some guess `g` that produces `0x02` at index `15` will ALSO pass the padding oracle (false `0x02 0x02` match)!
- **Fix:** When `pad_len == 1` and `oracle(crafted_prev, block)` returns `True`, flip byte `block_size - 2` in `crafted_prev` (XOR with `1`) and query the oracle a second time:
  - If the padding was truly `0x01`, changing byte `14` still leaves valid `0x01` padding!
  - If it was an accidental `0x02 0x02`, flipping byte `14` breaks it (`oracle` returns `False`), so keep searching!

Once byte `j` of the intermediate state `inter[j]` is found:
`inter[j] = guess ^ pad_len`, and `plaintext_block[j] = inter[j] ^ orig_prev[j]`.

## Level 3 — RFC 8439 ChaCha20 & AEAD Framing
In `chacha20_block(key, counter, nonce)`:
- Constants (4 little-endian uint32s): `0x61707865, 0x3320646e, 0x79622d32, 0x6b206574` (`"expand 32-byte k"`).
- State of 16 uint32 words: `constants(4) + key(8) + [counter] + nonce(3)`.
- Run 10 iterations of:
  - Column rounds: `(0,4,8,12)`, `(1,5,9,13)`, `(2,6,10,14)`, `(3,7,11,15)`
  - Diagonal rounds: `(0,5,10,15)`, `(1,6,11,12)`, `(2,7,8,13)`, `(3,4,9,14)`
- Add the initial state word-by-word mod $2^{32}$, pack as `<16I`.

In `aead_encrypt` / `aead_decrypt`:
- Derive `enc_key` and `mac_key` using HMAC-SHA256 with distinct domain labels (`b"aead-enc"` and `b"aead-mac"`).
- Frame `aad` and `ciphertext` with explicit 8-byte lengths (`struct.pack(">Q", len(aad)) + aad + struct.pack(">Q", len(ciphertext)) + ciphertext`) so moving bytes between `aad` and `ciphertext` cannot produce the same MAC!
