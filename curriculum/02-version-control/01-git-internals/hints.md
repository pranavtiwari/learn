# Hints for 02-01: Git Internals from Scratch

## Level 1 — Object Framing
Every Git object starts with an ASCII header followed by a NUL byte (`b"\x00"`):
```python
header = f"{obj_type} {len(data)}".encode("utf-8") + b"\x00"
store = header + data
sha1_hex = hashlib.sha1(store).hexdigest()
```
Write `zlib.compress(store)` to `repo_path / ".git" / "objects" / sha1_hex[:2] / sha1_hex[2:]`.

## Level 2 — Parsing with `cat_file`
After `zlib.decompress(...)`:
1. Split once on `b"\x00"` into `header, payload`.
2. Decode `header` as UTF-8 and split on space into `obj_type, size_str`.
3. Verify `int(size_str) == len(payload)` to catch corruption, then return `(obj_type, payload)`.

## Level 3 — Building Tree Objects
For `write_tree`:
- List all entries in `directory` sorted by `entry.name`, skipping `.git`.
- For a regular file: hash its bytes as `"blob"`, use mode `"100644"`.
- For a subdirectory: recursively call `write_tree(repo_path, entry)`, use mode `"40000"`.
- Convert each hex SHA-1 to 20 raw bytes with `bytes.fromhex(entry_sha)`.
- Concatenate `f"{mode} {entry.name}".encode("utf-8") + b"\x00" + raw_sha` for all entries, then call `hash_object(repo_path, tree_payload, obj_type="tree", write=True)`.
