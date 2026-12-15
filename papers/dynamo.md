# Paper Distillation: *Dynamo: Amazon's Highly Available Key-value Store*

**Authors:** Giuseppe DeCandia, Deniz Hastorun, Madan Jampani, Gunavardhan Kakulapati, Avinash Lakshman, Alex Pilchin, Swaminathan Sivasubramanian, Peter Vosshall & Werner Vogels (*SOSP*, 2007) | **Difficulty:** L3 (Systems Engineer)  
**Paired Lessons:** [`06-03`](../curriculum/06-distributed-systems/03-consistent-hashing/README.md), `06-04` (Quorums), [`06-02`](../curriculum/06-distributed-systems/02-logical-vector-clocks/README.md)

---

## 1. The Core Problem

For Amazon's shopping cart, **downtime equals lost revenue**: a customer must *always* be able to add an item to their cart, even during datacenter partitions or multi-node failures. Traditional primary-replica relational databases reject writes when the primary is unreachable.

Dynamo chooses **Availability + Partition Tolerance (AP)** over strict single-copy serializability—deferring conflict resolution to read time.

---

## 2. Key Mechanisms & Trade-offs

- **Consistent Hashing with Virtual Nodes:**
  - Nodes and keys share a 128-bit ring; each physical node claims $V$ virtual tokens (`vnodes`) to balance load uniformly and spread recovery across the whole cluster on failure.
- **Tunable Quorums ($N, R, W$):**
  - Replicate each key across the first $N$ **distinct physical nodes** clockwise on the ring (`preference list`).
  - **Strong Quorum Overlap:** $R + W > N$ guarantees a read quorum intersects at least one node from the latest write quorum (classic `(3, 2, 2)`).
  - **Sloppy Quorums & Hinted Handoff:** If primary replicas are unreachable, writes temporarily spill to healthy fallback nodes with a *hint* so writes never fail; hints replay once the owner returns.
- **Vector Clocks & Anti-Entropy:**
  - Every mutation carries a **Vector Clock** `[node, counter]` context. If two writes happen concurrently during a partition, Dynamo keeps **both sibling versions** and lets the client merge them (e.g., union of cart items!).
  - Background **Merkle Trees** per key range detect and repair silent replica divergence in $O(\log K)$ comparisons.

---

## 3. Production Failure Modes & Subtle Gotchas

- **Sibling Explosion:** If clients forget to pass back the causal context or merge poorly, a hot key accumulates hundreds of conflicting siblings, bloating reads.
- **Sloppy Quorum Violates Strict Freshness:** Under a network partition, hinted handoff lets `R + W > N` still return stale reads until hints converge!
- **Deletions Need Tombstones:** Simply removing a key locally causes a stale replica to resurrect the deleted item during read-repair!

---

## 4. Engineer's Takeaway
> You can trade strong consistency for **"always-writable" availability** using consistent hashing, `(N, R, W)` quorums, and vector clocks—provided your application semantics can cleanly reconcile concurrent conflicts.
