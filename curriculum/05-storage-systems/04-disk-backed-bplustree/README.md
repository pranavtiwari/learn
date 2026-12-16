# Lesson 05-04: Disk-Backed B+Tree Index

**Track:** `05-storage-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 120 min

---

## 1. Why This Matters

PostgreSQL, MySQL (InnoDB), SQLite, and LMDB rely on **B+Trees** for ordered primary indexes and fast point/range lookups. Unlike in-memory trees with Go pointers, a database B+Tree lives in **fixed-size 4 KB pages on disk**, bridged by an **LRU Buffer Pool Manager** so a multi-gigabyte index works smoothly even when RAM only holds a handful of pages!

---

## 2. Core Mental Model

### 4 KB Paged File Layout
- **Page 0 (Header Page):** Stores `[Magic(4B) | RootPageID(4B) | NextAllocPageID(4B)]`.
- **Node Header (7B):** Every internal and leaf page uses a packed sequential layout starting with `[Type(1B) | Count(2B) | Child0_or_NextPage(4B)]`.
- **Internal Nodes (`type = 1`):** Store $N$ separator keys and $N+1$ child `PageID`s packed sequentially (`[kLen(2B) | key | child(4B)]` after `Child0`):
  `C0 | K0 | C1 | K1 | ... | Kn-1 | Cn`
  Rule: all keys in `Ci` satisfy $K_{i-1} \le k < K_i$.
- **Leaf Nodes (`type = 2`):** Store sorted `(Key, Value)` entries packed sequentially (`[kLen(2B) | vLen(4B) | key | value]`) plus `NextPageID` pointing to the next leaf on the right for sequential `Scan(start, end)` without walking back up the tree!
- **Lazy Leaf Deletion:** `Delete(key)` removes the key from its leaf in-place without rebalancing or merging empty leaves. Sibling `NextPageID` links remain intact so `Scan` skips over empty leaves cleanly.

```text
          [ Internal Root: K=("m") ]
             /                 \
  [ Leaf 1: "a".."k" ] ---> [ Leaf 2: "m".."z" ] ---> (NextPageID = 0)
```

### Buffer Pool Manager (LRU Eviction + Dirty Flush)
- Keep at most `poolSize` pages cached in RAM (minimum `4`).
- Pin pages while inspecting/modifying them; mark modified pages `dirty = true`.
- When the cache is full and needs a new page, evict the **least-recently used unpinned page**—and if `dirty == true`, write its 4 KB buffer to `file.WriteAt(buf, int64(pageID)*PageSize)` before dropping it!

### Node Splits
When inserting into a leaf or internal node overflows the 4 KB page budget:
1. Split the sorted entries into left (`page`) and right (`newPage`, allocated via `allocPage()`).
2. For a **leaf split**, copy `right.keys[0]` up as the separator key, and link `left.nextPageID = right.pageID` (`right.nextPageID = oldNext`).
3. For an **internal split**, push the middle separator key `midKey` *up* to the parent (leaving left children on the left and right children on the right).
4. If the root itself splits, allocate a brand-new root internal page and update `header.RootPageID`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-04
```

Open `work/05-04/bplustree.go` and implement `BPlusTree`:
1. `Open(path string, poolSize int) (*BPlusTree, error)` — open or initialize the 4 KB paged file and buffer pool.
2. `(t *BPlusTree) Put(key string, value []byte) error` — insert or update, splitting overflowing leaves/internal nodes up to the root.
3. `(t *BPlusTree) Get(key string) ([]byte, error)` — traverse root → leaf, returning `ErrKeyNotFound` if absent.
4. `(t *BPlusTree) Delete(key string) error` — remove `key` from its leaf in-place (lazy leaf deletion; no-op if absent).
5. `(t *BPlusTree) Scan(start, end string) ([]Entry, error)` — descend to the starting leaf and walk `NextPageID` sibling pointers for `[start, end)`.
6. `(t *BPlusTree) Flush() error` & `(t *BPlusTree) Close() error` — flush all dirty pages + header to disk and `Sync()`.

Run the automated test suite:
```bash
./learn test 05-04
```

---

## 4. Further Reading
- Goetz Graefe, *Modern B-Tree Techniques* (Foundations and Trends in Databases, 2011)
- CMU 15-445 Database Systems — *Buffer Pool Manager & B+Tree Indexes*
