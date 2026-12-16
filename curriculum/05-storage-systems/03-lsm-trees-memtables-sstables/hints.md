# Hints for 05-03: LSM-Trees, Memtables & SSTables

## Level 1 — SkipList Memtable & Tombstone Representation
Store each memtable node as `{key string, value []byte, tombstone bool}`. Never delete a key from the memtable by removing its node—if an older SSTable still holds `key`, removing the node would resurrect the old value! Instead, overwrite the node with `tombstone = true`.
Use a seeded `math/rand.Rand` (e.g., `rand.New(rand.NewSource(42))`) for deterministic SkipList level generation.

## Level 2 — SSTable Binary Layout & Bloom Filter
An immutable SSTable file can store:
1. Sorted data entries `[Flags(1B) | KeyLen(4B) | ValLen(4B) | Key | Val]`.
2. A **sparse index** (e.g., every 16th key → byte offset in the data section) so `Get` seeks close to the target key rather than scanning from byte 0.
3. A **Bloom filter** bitset (e.g., `max(64, numEntries*10)` bits with 3 FNV-1a/double-hash probes) + footer offsets at the end of the file (`[DataEnd(8B) | IndexOffset(8B) | BloomOffset(8B) | Magic(4B)]`).

## Level 3 — K-Way Merge & Auto-Compaction
Assign each SSTable a monotonically increasing `id` (`seq`). Keep an in-memory ordered slice of SSTables ordered newest-first (`id` descending).
When `Compact()` runs:
- Read entries from SSTables **newest to oldest** (or tag each entry with `(tableID, entry)`).
- Merge in sorted `key` order; for duplicate keys, keep **only the entry from the highest `tableID`**.
- Because `Compact()` merges *all* SSTables down to the bottommost level `L1` (and does not touch live Memtable keys), you can safely drop all `tombstone == true` entries in the resulting `L1` SSTable!
- Write the new `L1` SSTable, `Sync()`, and remove the old compacted SSTables.
