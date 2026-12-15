# Hints for 03-06: Linux & Production Forensics — FD Leaks, Thread Dumps & Flamegraphs

## Level 1 — Three Snapshots, Three Aggregations

Each analyzer is the same shape: parse lines into structs, aggregate into a map, sort deterministically. Folded stacks merge identical `;`-joined paths by summing counts (a `BTreeMap<String, u64>` gives you the lexicographic sort for free). Hotspots are about prefixes: every sample credits *every prefix* of its path as inclusive, and only the full path as self. FD leaks group entries by pid and bucket the kind string. Deadlocks are a directed graph problem: thread → each holder of the lock it waits on.

### Start from the smallest function

`fold_samples` needs nothing but a `BTreeMap` and a join. `blocked_threads` is a filter + sort. Get those two passing before touching parsers or cycle detection.

## Level 2 — Parsing Rules and Edge Cases

- Folded lines: split at the **last** space (`rfind(' ')`), not the first — frame names may contain spaces. Trim each `;`-separated frame; any empty frame is malformed. Count must parse as `u64` and be `> 0`; both failures are `InvalidCount` carrying the whole trimmed line.
- FD lines: the target is the *remainder* of the line after the third field, trimmed — it can contain spaces (`/var/log/my app.log`). Skip blank lines and `#` comments. Missing target or bad integer → `MalformedLine`.
- Thread lines are strict: **exactly 5 tokens**, token 0 is `thread`, token 3 starts `waiting=`, token 4 starts `holds=`. `-` means none/empty. An empty item in the comma list (`holds=a,,b`, trailing comma) is malformed.
- Leak threshold is **strict**: report only `total_fds > min_fds`. A pid exactly at `min_fds` is excluded. Kind matching is exact (`socket`/`file`/`pipe`); anything else is `other`.
- Hotspot sort: inclusive desc, **then self desc**, then path asc. The self tie-break is what puts leaves above parents at equal inclusive counts.

## Level 3 — Cycle Detection and Normalization

Build `lock -> holders` first. A thread waiting on a lock it holds itself is a self-deadlock: record `[name]` directly and add **no** self-edge to the graph. Otherwise add edges to every *other* holder.

DFS with three colors (unvisited / on-stack / done) and an explicit stack. When you reach a neighbor that is currently on-stack, the cycle is the stack slice from that neighbor to the top — that is traversal order. Then normalize: rotate the slice so the smallest name is first. Collect cycles in a `BTreeSet<Vec<String>>` so duplicates collapse and the final list is already sorted lexicographically. Watch for the entry-chain case: `entry -> c -> b -> c` yields raw `[c, b]`, which must rotate to `[b, c]`.
