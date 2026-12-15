# Lesson 05-06: Transactions, ACID & Snapshot Isolation (MVCC)

**Track:** `05-storage-systems` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 120 min

> Reference: PostgreSQL's MVCC implementation and the Serializable Snapshot Isolation literature (see Further Reading).

---

## 1. Why This Matters

Concurrent transactions must look like they ran one at a time (**serializability**) without locking every row or blocking every reader. Multi-Version Concurrency Control (MVCC) is how PostgreSQL, Oracle, InnoDB, RocksDB (via snapshots), and CockroachDB achieve this: writers append *new versions* instead of overwriting in place, and readers pick the version visible to their snapshot. No read locks; writers never block readers.

Snapshot Isolation (SI) — the default in PostgreSQL — gives each transaction a stable snapshot and prevents dirty/non-repeatable reads and lost updates. But SI still permits **write skew**: two transactions each read a shared invariant, then write *disjoint* keys that jointly break it. Serializable Snapshot Isolation (SSI) closes most of that hole cheaply by tracking rw-antidependencies and aborting when they form a cycle through the committing transaction.

---

## 2. Core Mental Model

### Version chains and timestamps

Every key owns a chain of versions sorted by **commit timestamp** (`CommitTS`). The store keeps a commit counter: a transaction's snapshot is the counter value at `Begin`; a successful *writing* commit assigns `commitTS = ++nextTS` and appends one `Version` per written key. Read-only commits never advance the counter.

```text
key "a" version chain (oldest -> newest), sorted by CommitTS:

  Version{Value:"100", CommitTS:1} ---> Version{Value:"0", CommitTS:4} ---> Version{Deleted:true, CommitTS:7}
        ^                                  ^                                   ^
   txn snapshot=2 sees                snapshot=5 sees                    snapshot=9 sees
   this version                       this version ("0")                   a tombstone: key absent

visibility rule: a reader at snapshot S sees the newest version with CommitTS <= S.
versions with CommitTS > S are invisible; uncommitted (buffered) and aborted
writes never enter a chain at all, so they are never visible to anyone.
```

A transaction always reads its own buffered writes first (**read-your-writes**), then its snapshot. Because the snapshot never moves, reads are repeatable for free.

### First-committer-wins (write-write conflicts)

If, at commit time, any key in the write set has a latest committed version with `CommitTS > snapshot`, another transaction committed a write to that key after we began. Under both SI and Serializable we abort with `ErrConflict` and apply nothing — *first committer wins*. This prevents lost updates and also covers blind writes and delete-vs-write conflicts. Concurrency is not a correctness excuse: the loser retries with a fresh snapshot.

### Write skew vs. SSI rw-antidependency graphs

Write skew needs no shared written key: T1 reads `a,b` and zeroes `a`; T2 reads `a,b` and zeroes `b`; a joint invariant (e.g. `a + b >= 100`) is now broken, yet first-committer-wins sees no ww conflict. SI permits this anomaly.

SSI tracks **rw-antidependencies**: an edge `reader -> writer` whenever the reader read a version that the writer later superseded. At a Serializable commit we build candidate edges

- *outgoing*: for each key we read, each already-committed writer of that key whose `CommitTS > snapshot` (we read a stale version relative to them): `self -> writer`;
- *inbound*: for each key we write, each already-committed transaction whose read set contains that key: `reader -> self`;

add them to a *copy* of the persisted graph, and abort with `ErrSerializationFailure` if the copy contains a cycle through `self` (nothing is applied and the graph is unchanged). Otherwise the edges and a `txnInfo{id, snapshot, commitTS, readSet, writeSet}` record are persisted. Only Serializable transactions participate in this bookkeeping — run a store consistently in Serializable mode when you need the guarantee.

### Garbage collection and the horizon

Old versions are reclaimed only below a **watermark**: the oldest snapshot any still-active transaction might read. `CollectGarbage(watermark)` drops, per key, every version with `CommitTS <= watermark` *except the newest such version* (a transaction starting exactly at the watermark still needs it — and a kept tombstone correctly reports "absent"). A reader with snapshot `>= watermark` therefore keeps reading correctly, while versions newer than the watermark are never touched.

### Edge cases

- `Commit` on a finished transaction returns `ErrTxnDone`; `Abort`/`Rollback` discard buffers.
- A read-only transaction (`BeginReadOnly`) never conflicts; calling `Put`/`Delete` on it flags a violation and its `Commit` returns `ErrReadOnly`.
- `Get` returns a *copy* of the value; `Put` copies its input. Mutating either must not corrupt the store.
- `Scan(prefix)` merges snapshot-visible keys under the prefix with own writes (own deletes hide snapshot keys), sorted by key, and records the snapshot keys it returned in the read set.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 05-06
```

Open `work/05-06/mvcc.go` and implement an in-memory, mutex-guarded MVCC store:

```go
type IsolationLevel int
const ( SnapshotIsolation IsolationLevel = iota; Serializable )
func (l IsolationLevel) String() string

var ErrNotImplemented, ErrConflict, ErrSerializationFailure, ErrTxnDone, ErrReadOnly error

type Version struct { Value []byte; Deleted bool; CommitTS uint64; WriterID uint64 }

type Store struct { /* versions map[string][]Version; nextTS, nextTxnID uint64;
                       committedTxns map[uint64]*txnInfo;
                       antidependency map[uint64]map[uint64]bool; mu sync.Mutex */ }
func NewStore() *Store
func (s *Store) Version() uint64                       // current last commitTS (nextTS)
func (s *Store) Begin(level IsolationLevel) *Txn       // snapshot = current nextTS
func (s *Store) BeginReadOnly() *Txn
func (s *Store) GetLatest(key string) ([]byte, bool)   // read at the latest committed version
func (s *Store) CollectGarbage(watermark uint64)
func (s *Store) VersionCount(key string) int

type KeyValue struct { Key string; Value []byte }

type Txn struct { /* store, id, snapshot, isolation, writes, readSet, done, readOnly */ }
func (t *Txn) Get(key string) ([]byte, bool)
func (t *Txn) Scan(prefix string) []KeyValue
func (t *Txn) Put(key string, value []byte)
func (t *Txn) Delete(key string)
func (t *Txn) Commit() error
func (t *Txn) Rollback()
func (t *Txn) Abort()                                  // alias for Rollback
```

Behavior contract:

1. **Visibility:** `Get`/`Scan` see own writes first, else the newest version with `CommitTS <= snapshot` (absent if that version is a tombstone or no such version exists). Snapshot reads of keys are recorded in the read set.
2. **Commit order:** done → `ErrTxnDone`; read-only violation → `ErrReadOnly`; read-only/empty commits succeed without advancing `nextTS`; then write-write first-committer-wins (`ErrConflict`); then, for Serializable only, the SSI cycle check described above (`ErrSerializationFailure`); finally assign `commitTS = ++nextTS`, append versions in sorted-key order, and persist SSI bookkeeping.
3. **GC:** per key keep the newest version with `CommitTS <= watermark` plus all newer versions; drop the rest.

Run the automated test suite:

```bash
./learn test 05-06
./learn test 05-06 --solution
./learn bench 05-06 --solution
```

---

## 4. Further Reading

- PostgreSQL documentation, *Concurrency Control* / MVCC chapters — visibility maps, snapshot taking, and row-version (`xmin`/`xmax`) mechanics.
- Cahill, Röhm, and Fekete, "Serializable Isolation for Snapshot Databases" (SIGMOD 2008) — the SSI paper.
- Bailis et al., "What Goes Around Comes Around" — an operational guide to serialization anomalies, including write skew.
- Kleppmann, *Designing Data-Intensive Applications*, Ch. 7 (Transactions) — SI anomalies and SSI in practice.
