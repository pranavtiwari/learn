# Hints for 03-04: CPU Caches, Profiling & 10x Performance Optimization

## Level 1 — Count operations, not seconds
All budgets are counter ratios. Pick one cache model and apply it uniformly: a 64-slot direct-mapped cache where slot is `line % 64` and line is `byte_offset / 64`; every load/store in a kernel calls `touch(line)` after incrementing `loads`/`stores`. Naive kernels keep the textbook loop order (matmul `i,j,k`; column sums `j` outer, `i` inner; join nested loops; clamp via if/else chains). Optimized kernels change only loop order / branch shape / allocation site — arithmetic results must stay identical.

## Level 2 — Tiling order and predictor model
Blocked matmul: `ii, jj, kk` tiles, then `i, k, j` inside; output starts zeroed (count those stores and touches), A is touched once per `(i,k)` per `jj`-tile, B and C once per inner `j`. Blocked column sums: tile both `i` and `jj` ranges (`8 x 8` at `n=32` cuts misses ~8x vs the strided walk). `block == 0` means 1; clamp `block` with `.min(n)` per tile edge or odd sizes panic.
Branch model: `prev_taken` starts false; each element computes `clamped = (val != v)`; if it differs from `prev_taken`, `branch_mispredicts += 1`. Alternating clamp/no-clamp data flips every element. Branchless twin: sum `v.clamp(lo, hi)`, `comparisons += 1`, never touch branch fields.

## Level 3 — Joins, arenas, and the honesty invariant
Indexed join: build `HashMap<key, Vec<value>>` preserving right-side insertion order inside each bucket, probe once per left row (`comparisons += 1` per probe) — output order then matches nested loop exactly, duplicates included. Arena: one `Vec<u64>` of capacity given at construction, cursor `used`; `alloc` returns `(used, n)` and advances, `None` if it would overflow (`alloc(0)` succeeds at the cursor). `build_index_arena` counts exactly one allocation regardless of rows; naive counts one per row.
Pitfall: graders re-run with unseen sizes — hardcoding miss totals (e.g. adding a constant) passes visible ratios but fails hidden ones. Every counter increment must sit inside the loop that performs the real work.
