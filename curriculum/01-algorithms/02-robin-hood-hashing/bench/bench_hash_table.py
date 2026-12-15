"""Benchmark for Lesson 01-02: Robin Hood Hash Map."""

from __future__ import annotations

import time

from hash_table import RobinHoodHashMap


def main() -> None:
    n = 50_000
    keys = [f"user:{i}" for i in range(n)]
    m = RobinHoodHashMap()

    t0 = time.perf_counter()
    for i, k in enumerate(keys):
        m.put(k, i)
    t1 = time.perf_counter()

    hits = 0
    for k in keys:
        if m.get(k) is not None:
            hits += 1
    t2 = time.perf_counter()

    assert hits == n
    insert_s = t1 - t0
    lookup_s = t2 - t1
    print(f"RobinHoodHashMap Benchmark ({n:,} keys):")
    print(f"  Insert: {insert_s:.4f}s ({n / insert_s:,.0f} ops/sec)")
    print(f"  Lookup: {lookup_s:.4f}s ({n / lookup_s:,.0f} ops/sec)")


if __name__ == "__main__":
    main()
