# Hints for 12-04: Data-Oriented Design (AoS vs. SoA) & SIMD Vectorization

## Level 1 — Cache Lines, Stride, and Hot/Cold Separation
`ParticleAoS` is `#[repr(C)]` and 64 bytes (`CACHE_LINE_BYTES`), so every element sits on its own cache line when scanning a single 4-byte field like `x`. In `ParticlesSoA`, each field is a separate contiguous `Vec`, packing 16 `f32` values into every 64-byte line. For `simulate_cache_lines`, each element `i` touches the inclusive range of cache-line indices `[start / line_bytes ..= (start + access_width_bytes - 1) / line_bytes]` where `start = base_addr + i * stride_bytes`. Track the highest line already counted (`next_uncounted_line`) to count distinct lines in `O(1)` extra memory without a `HashSet`.

## Level 2 — Breaking Loop-Carried Dependencies and Handling Tails
A single `sum += a[i] * b[i]` forces the CPU to wait for each floating-point add before starting the next. In `dot_simd_chunked`, pair `a.chunks_exact(8)` and `b.chunks_exact(8)` and accumulate into `let mut lanes = [0.0f32; 8];` (`lanes[k] += ca[k] * cb[k]`), then combine `lanes` with a balanced pairwise tree (`(s01 + s23) + (s45 + s67)`) before adding the scalar `remainder()`. For `split_simd_aligned`, use `slice.as_ptr().align_offset(SIMD_LANES_F32 * size_of::<f32>())` to find the prologue length; if `offset >= slice.len()` or fewer than 8 elements remain after `offset`, return `(slice, &[], &[])`.

## Level 3 — Branchless Masked Updates and Exact Differential Equivalence
In `step_soa`, keep each axis update (`x` with `vx`, `y` with `vy`, `z` with `vz`) in its own helper taking `&mut [f32]` and `&[f32]` slices so Rust proves no mutable aliasing exists across columns. Process `chunks_exact_mut(8)` with a branchless conditional assignment:
```text
let next = pc[k] + vc[k] * dt;
pc[k] = if ac[k] { next } else { pc[k] };
```
This avoids multiplying inactive `NaN`/`inf` velocities by `0.0` while compiling cleanly to SIMD blend instructions. Always guard `count == 0 || access_width_bytes == 0 || line_bytes == 0` in `simulate_cache_lines`, handle `stride_bytes == 0` without multiplying, and assert `soa.is_consistent()` in `to_aos`, `filter_active_tagged_soa`, and `step_soa`.
