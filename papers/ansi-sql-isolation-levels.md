# Paper Distillation: *A Critique of ANSI SQL Isolation Levels*

**Authors:** Hal Berenson, Phil Bernstein, Jim Gray, Jim Melton, Elizabeth O'Neil & Patrick O'Neil (*SIGMOD*, 1995) | **Difficulty:** L3 (Systems Engineer)  
**Paired Lessons:** `05-06` (Transactions, ACID & MVCC)

---

## 1. The Core Problem

The SQL-92 standard tried to define isolation levels (`READ UNCOMMITTED`, `READ COMMITTED`, `REPEATABLE READ`, `SERIALIZABLE`) purely by forbidding three phenomena: **dirty reads**, **non-repeatable reads**, and **phantoms**.

Berenson et al. proved those definitions were ambiguous—missing multi-version **Snapshot Isolation (SI)** and leaving subtle anomalies like **lost updates** and **write skew** wide open in real databases!

---

## 2. Key Mechanisms & Trade-offs

- **Why Lock-Based Isolation Hurts Concurrency:**
  - Classic Two-Phase Locking (2PL) forces readers and writers to block each other, tanking throughput under mixed OLTP/reporting workloads.
- **Multi-Version Snapshot Isolation (MVCC):**
  - Each transaction $T$ reads from a consistent snapshot as of its start timestamp `T_start`—**readers never block writers, and writers never block readers!**
  - **First-Committer-Wins Rule:** If two concurrent transactions modify the **exact same row**, the second one to commit aborts.
- **The Famous Write-Skew Anomaly (Why SI $\ne$ Serializable!):**
  - Suppose at least 1 doctor must remain on-call (`Alice` and `Bob` are both on-call).
  - Both Alice and Bob start concurrent `Snapshot Isolation` transactions, read `count(on_call) == 2`, and each updates **their own distinct row** (`on_call = false`).
  - Because they modified **disjoint rows**, First-Committer-Wins allows both to commit—leaving **0 doctors on-call!**
  - True **Serializable Snapshot Isolation (SSI)** tracks read-write anti-dependencies (`rw`-conflicts) to catch and abort write skew.

---

## 3. Production Failure Modes & Subtle Gotchas

- **Assuming `REPEATABLE READ` (Postgres) = `SERIALIZABLE`:** Postgres `REPEATABLE READ` implements Snapshot Isolation—it prevents dirty/fuzzy/phantom reads *and* lost updates, **but allows write skew**!
- **Read-Modify-Write Without Locking Under `READ COMMITTED`:** Checking `balance >= 100` in app code and then running `UPDATE ... SET balance = ?` loses updates under concurrency unless you use atomic `UPDATE ... WHERE balance >= 100` or `SELECT ... FOR UPDATE`.

---

## 4. Engineer's Takeaway
> Snapshot Isolation makes reads fast and lock-free, but disjoint-row invariants (like quotas or on-call counts) can silently break via **write skew** unless you use explicit locks, constraints, or `SERIALIZABLE` isolation.
