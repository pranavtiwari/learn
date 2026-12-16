# Lesson 05-04: Disk-Backed B+Tree Index

**Track:** `05-storage-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 120 min

---

## 1. Why This Matters

PostgreSQL, MySQL (InnoDB), SQLite, and LMDB rely on **B+Trees** for ordered primary indexes, unique constraints, and low-latency point and range queries. Unlike LSM-Trees (which buffer writes in RAM and merge immutable SSTables in the background), a B+Tree organizes disk space into fixed-size **4 KB pages** updated in place, delivering predictable $O(\log_F N)$ point lookups—where high page fan-out $F$ keeps even multi-million-row trees only 3–4 levels tall.

In-memory trees use Go pointers, which vanish the instant a process exits and give no control over memory footprint. On disk, pointers become 32-bit `PageID` offsets (`int64(pageID) * 4096`), and a **Buffer Pool Manager** sits between the tree and the OS file, caching hot pages in RAM up to a fixed `poolSize`, tracking pin counts so active pages cannot be yanked out from under a traversal, and flushing dirty pages using an **LRU eviction** policy.

Implementing a disk-backed B+Tree from scratch bridges data structures and systems engineering. You learn why variable-length keys demand byte-budgeted splits instead of entry-count midpoints, how leaf sibling pointers turn range scans into sequential page walks, and why pin-count discipline is the lifeblood of buffer pool correctness.

---

## 2. Core Mental Model

### 4 KB Paged File Layout

The file is divided strictly into 4,096-byte (`PageSize`) blocks. Page `0` is the persistent header; pages `1..N` are internal or leaf nodes encoded with big-endian headers:

```text
Page 0 (Header):  [ Magic "BPT1" (4B) | RootPageID (4B) | NextAllocPageID (4B) | zero padding... ]

Internal (type=1): [ 1B Type=1 | 2B Count | 4B Child0 ] [ 2B kLen | Key | 4B Child_i+1 ] ...
Leaf     (type=2): [ 1B Type=2 | 2B Count | 4B NextPageID ] [ 2B kLen | 4B vLen | Key | Value ] ...
```

- **Routing invariant (Internal nodes):** An internal node with $N$ separator keys $K_0 < K_1 < \dots < K_{N-1}$ holds $N+1$ child `PageID`s $C_0, \dots, C_N$. Every key $k$ in subtree $C_i$ satisfies $K_{i-1} \le k < K_i$ (so `findChildIndex` picks the first $i$ where `keys[i] > key`).
- **Leaf sibling chain:** All values live in leaves, and each leaf stores `NextPageID` (`0` on the rightmost leaf). `Scan(start, end)` descends once to the leaf for `start` and walks `NextPageID` pointers linearly without ever climbing back up the tree:

```text
            [ Internal Root: K=("m") ]
               /                 \
  [ Leaf 1: "a".."k" ] ---> [ Leaf 2: "m".."z" ] ---> (NextPageID = 0)
```

### LRU Buffer Pool Manager

The buffer pool holds at most `poolSize` frames in RAM (clamped to a minimum of `4` so root-to-leaf splits always have enough pinned frames):

1. **`fetch(pageID)`:** On a cache hit, move the frame to the front (MRU) of the LRU list and increment `pins`. On a miss, run `evictIfNeeded()`, read `PageSize` bytes from `int64(pageID) * PageSize`, push to front, and set `pins = 1`.
2. **`evictIfNeeded()`:** While `len >= cap`, scan from the LRU back for the first frame with `pins == 0`. If `dirty == true`, write its 4 KB buffer back to disk via `WriteAt` before removing it from the map and LRU list.
3. **`allocPage()`:** Evict if full, assign `id := nextPageID++`, create a zeroed dirty frame with `pins = 1`.
4. **`unpin(pageID, dirty)`:** Set `fr.dirty = true` if modified and decrement `pins`. Note that even `Get` and `Scan` take an exclusive `t.mu.Lock()` because `fetch`/`unpin` mutate the LRU doubly-linked list and `pins`.

### Worked Split & Promotion Trace (Byte-Budgeted Splits)

With fixed-size keys, splitting at `len(entries)/2` works. With variable-size keys and values, 40 tiny entries followed by 12 huge 1,750-byte entries would produce an overflowing right half! Instead, `bestLeafSplit` and `bestInternalSplit` scan candidate split points `mid` and pick the one minimizing `max(leftBytes, rightBytes)` (breaking ties by smallest size difference), verifying both halves fit inside `PageSize` **before** calling `allocPage()`:

```text
Leaf Overflow (40 tiny + 12 large entries):
  1. Split at byte-balanced mid -> Left (<= 4096B), Right (<= 4096B)
  2. Allocate Right page; set Right.nextPage = Leaf.nextPage; Left.nextPage = Right.pageID
  3. Copy separator key Right.entries[0].Key UP to parent internal node

Internal Overflow:
  1. Insert (promotedKey, rightChild); serialized size > 4096B
  2. Pick byte-balanced mid; upKey := keys[mid]
  3. Left keeps keys[:mid], children[:mid+1]; Right keeps keys[mid+1:], children[mid+1:]
  4. PUSH upKey UP to parent (not duplicated in children)
  5. If root splits -> allocate new internal root with keys=[upKey], children=[oldRoot, rightID]
```

### Lazy Deletion & Engine Trade-offs

`Delete(key)` locates the target leaf, removes the entry from `leaf.entries` in-place, re-encodes the page, and marks it dirty—without rebalancing or merging underfull pages. Sibling `NextPageID` links stay intact, so `Scan` skips over empty leaves cleanly. Compared to an LSM-Tree (`05-03`), a B+Tree avoids compaction storms and multi-file read amplification, at the cost of random page write-backs and internal page fragmentation after heavy deletes.

### Failure Modes & Edge Cases

- **Oversized entries:** Reject entries where `len(key)+len(value)+16 > PageSize/2` upfront so a single entry never forces an unsplittable page.
- **Pin leaks on error paths:** Every error return after `fetch` or `allocPage` must `unpin` the frame; otherwise pinned pages accumulate until `evictIfNeeded` fails with buffer pool exhaustion.
- **Corrupt file validation on `Open`:** Non-empty files whose size is not a positive multiple of `PageSize`, whose magic is not `"BPT1"`, or whose `rootID == 0 || rootID >= nextID` must be rejected cleanly.
- **Persistence & closed handles:** Mutations stay in the buffer pool until eviction, `Flush()`, or `Close()`; `Flush()` writes all dirty frames plus Page `0` and calls `Sync()`. Operations after `Close()` return an error (`errTreeClosed`), while repeated `Close()` returns `nil`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-04
```

Open `work/05-04/bplustree.go` and implement `BPlusTree` (`PageSize = 4096`, `ErrKeyNotFound`, `Entry`):

1. **`Open(path string, poolSize int) (*BPlusTree, error)`** — initialize Page `0` + empty leaf Page `1` on a new file, or validate Page `0` (`"BPT1"` magic, size alignment, page IDs) on an existing file and create the LRU buffer pool (`min 4`).
2. **`(t *BPlusTree) Put(key string, value []byte) error`** — reject oversized entries, descend recursively to update or insert, perform byte-budgeted leaf/internal splits, and allocate a new root internal page when the root splits.
3. **`(t *BPlusTree) Get(key string) ([]byte, error)`** — traverse root → leaf, binary-search leaf entries, and return a cloned copy of `Value` or `ErrKeyNotFound`.
4. **`(t *BPlusTree) Delete(key string) error`** — remove `key` from its leaf in-place and mark dirty (no-op if absent).
5. **`(t *BPlusTree) Scan(start, end string) ([]Entry, error)`** — return `nil, nil` if `start >= end`; otherwise descend to `start`'s leaf and walk `NextPageID` sibling pointers collecting cloned entries in `[start, end)`.
6. **`(t *BPlusTree) Flush() error` & `(t *BPlusTree) Close() error`** — flush all dirty pool frames + Page `0` header and `Sync()`; `Close()` flushes and closes the file idempotently.

Run the automated test suite:
```bash
./learn test 05-04
```

---

## 4. Further Reading
- Goetz Graefe, *Modern B-Tree Techniques* (Foundations and Trends in Databases, 2011)
- CMU 15-445 Database Systems — *Buffer Pool Manager & B+Tree Indexes*
- O'Neil et al., *The Log-Structured Merge-Tree* (B+Tree vs. LSM-Tree write amplification) — [papers/lsm-tree.md](../../../papers/lsm-tree.md)
- Hardware latency numbers (4 KB NVMe random reads & cache hierarchy) — [guides/latency-numbers.md](../../../guides/latency-numbers.md)
