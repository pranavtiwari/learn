# Paper Distillation: *Zanzibar: Google's Consistent, Global Authorization System*

**Authors:** Ruoming Pang, Ramón Cáceres, Mike Burrows, Zhichen Chen, Pratik Dave, Nathan Germer, Alexander Glerum et al. (*USENIX ATC*, 2019) | **Difficulty:** L3 (Systems Engineer)  
**Paired Lessons:** `08-05` (AuthN/AuthZ at Scale & Mini Zanzibar)

---

## 1. The Core Problem

Every product—Google Drive, YouTube, Cloud IAM, GitHub—needs to answer one question millions of times per second at `< 10 ms` latency: **"Can user `U` perform action `R` on object `O`?"**

Simple RBAC (`role == "admin"`) breaks down for nested hierarchical sharing (e.g., *Alice is in Group Eng → Group Eng is editor of Folder X → Doc Y inherits from Folder X*). Worse, naive caching creates the **New Enemy Problem**: Alice removes Bob from a doc, then writes a secret—if a stale authorization cache still says Bob has access, Bob reads the secret!

---

## 2. Key Mechanisms & Trade-offs

- **Relation Tuples (ReBAC — Relationship-Based Access Control):**
  - Store all permissions uniformly as graph edges:
    `<object>#<relation>@<user_or_userset>`
    e.g., `doc:readme#viewer@group:eng#member` and `group:eng#member@user:alice`.
  - Authorization `Check(user, relation, object)` becomes graph reachability over declarative namespace rewrite rules (`owner → editor → viewer`).
- **Solving the "New Enemy" Problem with `Zookies`:**
  - Stored in Spanner with MVCC timestamps. When a doc is modified or permissions change, Zanzibar returns an opaque consistency token (**Zookie**) encoding a snapshot timestamp $t$.
  - Subsequent `Check` calls pass that Zookie, guaranteeing Zanzibar evaluates permissions at a snapshot **at least as fresh as $t$**—fast cached reads without stale-permission security leaks!
- **Performance Tricks at 10M+ QPS:**
  - **Leopard Indexing:** Materialized/denormalized transitive group-membership bitmaps in RAM for deeply nested groups.
  - **Request Hedging & Hot-Spot Deduplication:** Hedge slow graph walks across replicas and collapse identical concurrent sub-queries.

---

## 3. Production Failure Modes & Subtle Gotchas

- **Cyclic Group Memberships:** `Group A → Group B → Group A` puts a naive recursive `Check()` into an infinite loop unless you track a `visited` set and depth limit!
- **Stale AuthZ Caches After Revocation:** Caching `allow=true` for 60 seconds without Zookie/version fencing lets revoked users keep accessing newly written data.

---

## 4. Engineer's Takeaway
> Modeling permissions as a **uniform relationship graph (`object#relation@subject`)** paired with **causal freshness tokens (`Zookies`)** scales fine-grained authorization globally without sacrificing revocation safety.
