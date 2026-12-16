# Hints for 12-03: GPU Architecture, Roofline & Memory-Bound vs. Compute-Bound Kernels

## Level 1 — Intensity vs. Ridge, and the Three SIMT Taxes
Everything compares against the ridge `peak_flops / peak_bandwidth` (20 for the teaching GPU). Warp efficiency is active lanes over executed-instruction capacity; coalescing efficiency is requested bytes over distinct-transaction bytes; bank cost is the busiest bank's count. Get those three ratios and every report field follows.

## Level 2 — Edge Semantics and Clipped Tiling
`bytes == 0 && flops > 0` means infinite intensity, not an error; both zero means 0. Warp entries clamp to `warp_size`; transaction size 0 behaves as 1. For tiled traffic, loop over tile origins with `min(origin + tile, n)` per edge: each output tile loads an `h×d` A-tile and a `d×w` B-tile per k-tile, which handles non-divisible `n` with no special cases. Tile 1 must degenerate exactly to naive traffic (2n³ + n² elements).

## Level 3 — Occupancy Caps and the Tile/8 Rule
Occupancy = active warps over max warps, where blocks per SM is the min of the thread limit and the shared-memory limit (0 shared = no limit), and each block costs `ceil(threads / warp_size)` warps. For large square matmul, tiled intensity tends to `tile / 8` FLOP/byte (8 = f64 bytes), so crossing ridge 20 needs tile > 160 — a tile-64 "optimization" is still memory-bound on the teaching GPU. Pitfall: summing tiled traffic over full tiles without clipping overcounts edges and breaks the tile-1 identity.
