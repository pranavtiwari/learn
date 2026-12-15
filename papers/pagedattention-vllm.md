# Paper Distillation: *Efficient Memory Management for Large Language Model Serving with PagedAttention (vLLM)*

**Authors:** Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, Ying Sheng, Lianmin Zheng, Cody Hao Yu, Joseph E. Gonzalez, Hao Zhang & Ion Stoica (*SOSP*, 2023) | **Difficulty:** L4 (Staff / Principal)  
**Paired Lessons:** `09-05` (KV-Cache Inference), `03-02` (Virtual Memory)

---

## 1. The Core Problem

During autoregressive LLM serving, caching previous tokens' Key and Value tensors (**KV Cache**) avoids recomputing the prompt on every generated token—but makes serving **GPU VRAM-capacity bound**:
- A single 13B-parameter request can consume > 1 GB of KV cache.
- Because output length is **unknown up front**, naive serving engines pre-allocate a single **contiguous buffer** sized for `max_seq_len` (e.g., 2,048 or 8,192 tokens) per request!
- Result: **60%–80% of GPU memory is wasted** on internal fragmentation (unused reserved slots) and external fragmentation—capping batch size and tanking throughput.

---

## 2. Key Mechanisms & Trade-offs

- **OS Virtual Memory Paging Applied to KV Caches (`PagedAttention`):**
  - Split each request's logical KV cache into fixed-size **KV blocks** (e.g., `16 tokens` per block—just like OS 4 KB memory pages!).
  - Blocks do **not** need to be contiguous in physical GPU VRAM! A lightweight **Block Table** per sequence maps `logical_block_id → physical_block_id`.
  - A custom attention kernel gathers physical blocks on the fly during attention computation, cutting KV waste down to **< 4%** (at most one partially filled final block per request!).
- **Copy-on-Write Memory Sharing:**
  - When multiple requests share a long **system prompt**, or beam search/parallel sampling branches from one prefix, they map to the **exact same physical KV blocks** with reference counts (`ref_count > 1`)—copying only when a sequence diverges!
- **Continuous (Iteration-Level) Batching:** Freeing finished sequences at every single token step lets new requests slot right in, multiplying GPU utilization.

---

## 3. Production Failure Modes & Subtle Gotchas

- **VRAM Exhaustion & Preemption:** Under burst traffic where all sequences grow simultaneously, free physical blocks can hit zero—requiring **eviction/swapping** to CPU RAM or recomputation (losing latency if swap bandwidth saturates).
- **Block Size Trade-off:** Blocks that are too small increase block-table lookup overhead; blocks that are too large re-introduce tail-block internal fragmentation.

---

## 4. Engineer's Takeaway
> Classic OS **virtual memory paging and copy-on-write** solve modern LLM serving fragmentation: decoupling logical token positions from contiguous physical GPU VRAM unlocks 2x–4x higher serving throughput.
