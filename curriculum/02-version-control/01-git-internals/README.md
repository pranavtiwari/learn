# Lesson 02-01: Git Internals from Scratch

**Track:** `02-version-control` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Most developers memorize Git incantations (`git rebase`, `git reset --hard`) without knowing what lives inside `.git/`. Once you realize Git is **just a tiny content-addressable key-value store + a Merkle DAG**, every Git command becomes obvious.

This same architecture—content-addressed immutable objects linked by cryptographic hashes—also powers Docker image layers, Nix, IPFS, and distributed build caches (Bazel/Buck2).

---

## 2. Core Mental Model

### The Object Store (`.git/objects/`)
Every object in Git (a **blob**, **tree**, or **commit**) is stored using the exact same format:

```text
raw_object = b"<type> <byte_length>\x00<payload>"
sha1_hex   = hashlib.sha1(raw_object).hexdigest()
path       = .git/objects/<sha1_hex[:2]>/<sha1_hex[2:]>
disk_bytes = zlib.compress(raw_object)
```

For example, hashing `b"hello world\n"` as a `blob`:
- Raw object: `b"blob 12\x00hello world\n"`
- SHA-1: `3b18e512dba79e4c8300dd08aeb37f8e728b8dad` (identical to `printf "hello world\n" | git hash-object --stdin`!)

### The Three Core Object Types

```mermaid
flowchart TD
    C2["Commit (SHA-1)<br/>tree: T1<br/>parent: C1<br/>msg: Add README"] --> C1["Commit (SHA-1)<br/>tree: T0<br/>msg: Initial commit"]
    C2 --> T1["Tree (SHA-1)<br/>100644 README.md -> B1<br/>40000 src -> T2"]
    T1 --> B1["Blob (SHA-1)<br/>README.md bytes"]
    T1 --> T2["Tree (SHA-1)<br/>100644 main.py -> B2"]
    T2 --> B2["Blob (SHA-1)<br/>main.py bytes"]
```

1. **Blob**: Raw file bytes (no filename, no permissions). Two identical files anywhere in history share one blob automatically.
2. **Tree**: A directory snapshot. Entries are sorted by name and encoded as:
   ```text
   b"<mode> <name>\x00<20-byte-raw-sha1>"
   ```
   - Regular file mode: `100644`
   - Directory (subtree) mode: `40000`
3. **Commit**: Points to a root `tree` SHA-1, zero or more `parent` SHA-1s, author/committer metadata, and a commit message:
   ```text
   tree <tree_sha>
   parent <parent_sha>   # omitted for root commit
   author <author> <timestamp> +0000
   committer <author> <timestamp> +0000

   <message>
   ```

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 02-01
```

Open `work/02-01/minigit.py` and implement:
1. `init_repo(repo_path)` — create `.git/objects`, `.git/refs/heads`, and `.git/HEAD` (`ref: refs/heads/main\n`).
2. `hash_object(repo_path, data, obj_type="blob", write=True)` — compute the exact Git SHA-1 and (if `write=True`) store the zlib-compressed object under `.git/objects/xx/yyyy...`.
3. `cat_file(repo_path, sha1_hex)` — read, decompress, and return `(obj_type, payload_bytes)`.
4. `write_tree(repo_path, directory=None)` — recursively hash a directory (skipping `.git`) into Git `tree` objects and return the root tree SHA-1.
5. `commit_tree(repo_path, tree_sha, message, parent_sha=None, author="Learner <learner@example.com>", timestamp=0)` — create and store a `commit` object and return its SHA-1.

Run the automated test suite:
```bash
./learn test 02-01
```

---

## 4. Further Reading
- *Pro Git*, Chapter 10: [Git Internals — Git Objects](https://git-scm.com/book/en/v2/Git-Internals-Git-Objects)
- Mary Rose Cook, *Git from the Inside Out*
