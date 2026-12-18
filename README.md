# Elements of Software Engineering (`learn`)

> **Build from first principles. Master systems, scale, and craft.**

A self-paced, hands-on repository for becoming a deeply capable software engineer—covering algorithms, version control, operating systems, networking, storage engines, distributed systems, cloud/SRE, security, compilers, and AI/ML systems from scratch.

Every lesson pairs **concise, first-principles reading material** with a **real coding exercise** verified by an automated test suite.

---

## Quickstart

```bash
# 1. Check which language toolchains are installed on your machine
./learn doctor

# 2. Browse available lessons (or filter by track, level, or language)
./learn list
./learn list --level L1
./learn list --track distributed

# 3. Get the next recommended lesson
./learn next

# 4. Start a lesson (copies starter code into a gitignored work/<id>/ folder)
./learn start 01-02

# 5. Read the lesson README, implement your solution, and run the evaluator
./learn test 01-02

# 6. Stuck? Reveal progressive hints (levels 1, 2, 3)
./learn hint 01-02 --level 1

# 7. Track your progress across tracks and difficulty tiers
./learn status
```

Your code lives in `work/` (gitignored), so pulling updates from this repository will **never** conflict with your solutions.

---

## The Book (One Page Per Module)

**[📖 Elements of Software Engineering (`BOOK.md`)](BOOK.md)** — *From Clean Code and Kernels to Consensus and AI.* A book-style tour of all 21 modules: what each module teaches, what you'll be able to do, every lesson in order, and what you'll build. Start there for the big picture, then follow the lesson links.

## Four Ways to Follow This Repo

1. **Sequential Path** → [PATH_SEQUENTIAL.md](PATH_SEQUENTIAL.md)  
   Follow a curated end-to-end order from foundations to distributed systems and AI from scratch.
2. **By Difficulty Level** → [PATH_BY_LEVEL.md](PATH_BY_LEVEL.md)  
   Jump straight into **L1 (Foundations)**, **L2 (Builder)**, **L3 (Systems Engineer)**, or **L4 (Staff / Principal)**.
3. **Paper Reading Sequence Track** → [PATH_PAPERS.md](PATH_PAPERS.md)  
   Read 30 landmark computer science & AI papers in a progressive 6-phase sequence paired with hands-on exercises.
4. **By Topic Track** → [`tracks/`](tracks/)  
   Dive deep into a single discipline:

| Track | Topic | Primary Language | Roadmap |
|---|---|---|---|
| `00` | Software Craftsmanship & Engineering Foundations | Python | [tracks/00-foundations.md](tracks/00-foundations.md) |
| `01` | Algorithms & Practical Data Structures | Python | [tracks/01-algorithms.md](tracks/01-algorithms.md) |
| `02` | Version Control & Engineering Workflow | Python | [tracks/02-version-control.md](tracks/02-version-control.md) |
| `03` | Computer Systems, OS & Performance Engineering | Rust | [tracks/03-systems-os.md](tracks/03-systems-os.md) |
| `04` | Networking & Web Internals | Go | [tracks/04-networking.md](tracks/04-networking.md) |
| `05` | Storage Systems & Databases | Go | [tracks/05-storage-systems.md](tracks/05-storage-systems.md) |
| `06` | Distributed Systems | Go | [tracks/06-distributed-systems.md](tracks/06-distributed-systems.md) |
| `07` | Cloud Deployments, Containers & SRE | Go | [tracks/07-cloud-sre.md](tracks/07-cloud-sre.md) |
| `08` | Cryptography & Security | Python | [tracks/08-cryptography-security.md](tracks/08-cryptography-security.md) |
| `09` | AI & ML Systems from First Principles | Python | [tracks/09-ai-systems.md](tracks/09-ai-systems.md) |
| `10` | Compilers, Interpreters & Developer Tooling | Rust | [tracks/10-compilers.md](tracks/10-compilers.md) |
| `11` | Data Engineering, Columnar Storage & Streaming | Go | [tracks/11-data-streaming.md](tracks/11-data-streaming.md) |
| `12` | Hardware Sympathy, Lock-Free Concurrency & GPUs | Rust | [tracks/12-hardware-gpu.md](tracks/12-hardware-gpu.md) |
| `13` | Deterministic Simulation, Verification & Reliability | Go | [tracks/13-simulation-verification.md](tracks/13-simulation-verification.md) |
| `14` | Numerical Computing, Probability & Quantitative Engineering | Python | [tracks/14-numerical-quant.md](tracks/14-numerical-quant.md) |
| `15` | Browser Internals, Reactive UI & Local-First CRDTs | Python | [tracks/15-frontend-crdts.md](tracks/15-frontend-crdts.md) |
| `16` | Large-Scale System Design, APIs & Capstones | Go | [tracks/16-system-design-capstones.md](tracks/16-system-design-capstones.md) |
| `17` | Compression & Information Theory | Python | [tracks/17-compression-info-theory.md](tracks/17-compression-info-theory.md) |
| `18` | Production Observability, APM & Ops Tooling | Python | [tracks/18-production-observability.md](tracks/18-production-observability.md) |
| `19` | User Experience, HCI & Developer Experience | Python | [tracks/19-ux-hci.md](tracks/19-ux-hci.md) |
| `20` | Coding with AI Agents & Agentic Workflows | Python | [tracks/20-agentic-coding.md](tracks/20-agentic-coding.md) |

---

## Beyond Lessons: Production Craft & Field Guides

- **Production Incident Labs (`./learn incident`)** → [`incidents/`](incidents/)  
  Debug realistic broken production services under simulated load and outages (e.g., `./learn incident start inc-01`).
- **Performance Benchmarks (`./learn bench`)**  
  Measure throughput, latency, and allocations on your implementations (`./learn bench 01-02`, `./learn bench 06-03`).
- **Quick-Reference Field Guides** → [`guides/`](guides/)  
  [Jeff Dean's Latency Numbers](guides/latency-numbers.md), [Debugging Playbook](guides/debugging-playbook.md), [Crypto Decision Table](guides/crypto-decision-table.md), and [Observability Stack Guide](guides/observability-stack.md).
- **Annotated Classic Papers (30 Papers)** → [PATH_PAPERS.md](PATH_PAPERS.md) / [`papers/`](papers/)  
  1-page engineer's distillations of 30 landmark systems, security, storage, and AI papers paired with hands-on lessons.
- **RFC & Design Critique Drills** → [`rfcs/`](rfcs/)  
  Spot production flaws in realistic design docs before writing code.

See [ROADMAP.md](ROADMAP.md) for the complete master syllabus, and [CONTRIBUTING.md](CONTRIBUTING.md) to add new lessons.
