# Lesson 02-01: Git Internals from Scratch

**Track:** `02-version-control` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Most developers memorize Git incantations (`git rebase`, `git cherry-pick`, `git reset --hard`) without knowing what lives inside `.git/`. When a rebase goes sideways or `HEAD` becomes detached, Git feels like unpredictable magic—when in reality it is one of the cleanest data structures in software engineering: a **content-addressable key-value store** paired with an **immutable Merkle DAG**.

Once you see that commits, directories, and file contents are just immutable objects named by the SHA-1 hash of their bytes—and branches are tiny text files storing a single 40-character hash—every Git command reduces to creating objects or moving pointers. Even better, that exact architecture powers Docker/OCI image layers, Nix store derivations, IPFS, and distributed build caches like Bazel and Buck2: content addressing gives you automatic deduplication, safe concurrency, and cryptographic tamper evidence for free.

---

## 2. Core Mental Model

### 2.1 Repository Layout & Refs

A minimal Git repository needs only two directories and one symbolic pointer file:

```text
repo/
└── .git/
    ├── HEAD                # "ref: refs/heads/main\n"
    ├── objects/
    │   └── 3b/
    │       └── 18e512dba79e4c8300dd08aeb37f8e728b8dad
    └── refs/
        └── heads/          # branch tip files live here
```

Everything inside `.git/objects/` is **immutable**: once written, an object never changes because its filename *is* its hash. Mutability lives solely in `.git/refs/` and `.git/HEAD`, which advance as new commits are created.

### 2.2 Content-Addressed Storage & Object Framing

Every object in Git—whether a **blob**, **tree**, or **commit**—passes through the exact same framing pipeline before hitting disk:

```text
raw_object = b"<type> <byte_length>\x00<payload>"
sha1_hex   = hashlib.sha1(raw_object).hexdigest()       # 40 lowercase hex chars
path       = .git/objects/<sha1_hex[:2]>/<sha1_hex[2:]> # 256-bucket fanout directory
disk_bytes = zlib.compress(raw_object)
```

Splitting the first two hex characters (`3b/`) into a subdirectory avoids dumping hundreds of thousands of files into a single directory (which slows down POSIX filesystem directory lookups).

**Worked trace:** Hash `b"hello world\n"` (12 bytes) as a `blob`:

1. Frame header + payload: `b"blob 12\x00hello world\n"`.
2. Compute SHA-1: `3b18e512dba79e4c8300dd08aeb37f8e728b8dad` (byte-for-byte identical to `printf "hello world\n" | git hash-object --stdin`).
3. Compress with `zlib.compress(...)` and write to `.git/objects/3b/18e512dba79e4c8300dd08aeb37f8e728b8dad` when `write=True`.

Reading an object back (`cat_file`) reverses the pipeline: decompress with `zlib.decompress`, split on the **first** `\x00` byte (`header, payload = raw.split(b"\x00", 1)`), parse `obj_type, size_str = header.decode().split(" ", 1)`, verify `len(payload) == int(size_str)`, and return `(obj_type, payload)`.

### 2.3 Blobs, Trees & Commits (The Merkle DAG)

```mermaid
flowchart TD
    C2["Commit (SHA-1)<br/>tree: T1<br/>parent: C1<br/>msg: Add README"] --> C1["Commit (SHA-1)<br/>tree: T0<br/>msg: Initial commit"]
    C2 --> T1["Tree (SHA-1)<br/>100644 README.md -> B1<br/>40000 src -> T2"]
    T1 --> B1["Blob (SHA-1)<br/>README.md bytes"]
    T1 --> T2["Tree (SHA-1)<br/>100644 main.py -> B2"]
    T2 --> B2["Blob (SHA-1)<br/>main.py bytes"]
```

| Object Type | Role | Payload Encoding | Key Property |
|---|---|---|---|
| **Blob** | File contents | Raw bytes (`b"..."`) | Stores *no* filename, timestamps, or permissions; identical files anywhere deduplicate automatically |
| **Tree** | Directory snapshot | Concatenated entries: `b"<mode> <name>\x00<20-byte-raw-sha1>"` | Binary 20-byte digests (not 40-char hex!), sorted deterministically |
| **Commit** | History node | UTF-8 headers (`tree`, optional `parent`, `author`, `committer`), blank line `\n`, message | Forms a Directed Acyclic Graph (DAG) via `parent` links |

Two formatting rules make `write_tree` and `commit_tree` compatible with real Git:

1. **Tree entry sorting & modes:** Regular files use mode `100644`; subdirectories use mode `40000` (note: no leading zero!). Git sorts tree entries lexicographically by name, treating directories *as if* they had a trailing `/` (so `foo-bar` sorts before `foo/`, because `'-'` is ASCII `0x2D` and `'/'` is `0x2F`).
2. **Commit layout:**
   ```text
   tree <tree_sha>
   parent <parent_sha>   # omit this line completely for a root commit
   author <author> <timestamp> +0000
   committer <author> <timestamp> +0000

   <message>
   ```
   A single blank line separates the metadata headers from the commit message body.

### 2.4 Immutability & Tamper Evidence

Because every `tree` embeds the 20-byte SHA-1 of its child blobs and subtrees, and every `commit` embeds the SHA-1 of its root `tree` and `parent` commit, Git's history is a **Merkle DAG**. Changing even one bit inside a file years ago changes that blob's SHA-1, which changes every enclosing tree's SHA-1, which changes that commit's SHA-1 and every descendant commit's SHA-1. You cannot silently rewrite history without changing the commit hash at the tip.

### Failure Modes & Edge Cases

- **Splitting on all `\x00` bytes in `cat_file`:** Binary blobs and `tree` payloads legitimately contain `\x00` bytes! Always use `raw.split(b"\x00", 1)` (maximum 1 split), never `raw.split(b"\x00")`.
- **Hex vs. raw 20-byte SHA-1 in trees:** Storing the 40-character ASCII hex string inside a `tree` entry instead of `bytes.fromhex(sha1_hex)` (20 bytes) produces valid-looking data that real `git` rejects and fails binary tree parsers.
- **Forgetting to skip `.git` in `write_tree`:** Recursing into `.git/` hashes the object database into itself! Always skip `.git` (and avoid writing anything inside `.git` to the tree).
- **Character length vs. byte length:** The header `<type> <len>\x00` counts **bytes** (`len(data)`), not Unicode `str` characters.
- **`write=False` must remain side-effect free:** `hash_object(..., write=False)` returns the deterministic 40-char SHA-1 without creating `.git/objects/xx/` directories or writing files.
- **Root commit `parent_sha=None`:** Omit the `parent ...` line completely rather than writing `parent None`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 02-01
```

Open `work/02-01/minigit.py` and implement all five functions using Python stdlib (`hashlib`, `zlib`, `pathlib`):

1. `init_repo(repo_path: Path) -> None` — create `.git/objects`, `.git/refs/heads`, and write `ref: refs/heads/main\n` to `.git/HEAD`.
2. `hash_object(repo_path: Path, data: bytes, obj_type: str = "blob", write: bool = True) -> str` — frame `data` with `<obj_type> <len>\x00`, compute the 40-char SHA-1 hex digest, and if `write=True`, write `zlib.compress(raw)` to `.git/objects/<hex[:2]>/<hex[2:]>` (creating the parent directory if needed).
3. `cat_file(repo_path: Path, sha1_hex: str) -> tuple[str, bytes]` — locate and decompress `.git/objects/<hex[:2]>/<hex[2:]>`, parse `<type> <size>\x00<payload>`, verify the payload size, and return `(obj_type, payload_bytes)`.
4. `write_tree(repo_path: Path, directory: Path | None = None) -> str` — recursively snapshot `directory` (defaulting to `repo_path`), skipping `.git`; write blobs (`100644`) for files and recursive subtrees (`40000`) for directories, sort entries deterministically, encode `<mode> <name>\x00<20B_digest>`, and store via `hash_object(..., obj_type="tree")`.
5. `commit_tree(repo_path: Path, tree_sha: str, message: str, parent_sha: str | None = None, author: str = "Learner <learner@example.com>", timestamp: int = 0) -> str` — format the commit payload (omitting `parent` when `parent_sha is None`), store via `hash_object(..., obj_type="commit")`, and return the 40-char commit SHA-1.

Run the automated test suite:
```bash
./learn test 02-01
```

---

## 4. Further Reading

- *Pro Git*, Chapter 10: [Git Internals — Git Objects](https://git-scm.com/book/en/v2/Git-Internals-Git-Objects) — official specification of loose objects, trees, and commits.
- Mary Rose Cook, *Git from the Inside Out* — step-by-step walkthrough of the commit graph and refs.
- [`../../../papers/myers-diff.md`](../../../papers/myers-diff.md) — how Git computes minimal line diffs between two stored tree/blob snapshots.
