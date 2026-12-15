# Lesson 07-01: Containers from Scratch & Multi-Stage Dockerfiles

**Track:** `07-cloud-sre` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

A container is not a lightweight VM: there is no guest kernel and no emulated hardware. The host kernel shares one kernel across every container, and isolation comes from two orthogonal mechanisms — **namespaces** decide what a process can *see* (its own PID 1, mount tree, network interfaces, hostname…), while **cgroups** decide how much it may *consume* (CPU weight, memory ceiling, PID count). That split explains nearly every production container behaviour: `ps` inside a container showing one process, `--memory` OOM-kills, a `FROM scratch` image being just tarballs.

Images make this concrete. An OCI image is a stack of immutable tar layers; running it means assembling one root filesystem by applying those layers in order, honouring deletions encoded as special whiteout files. Layer merging is also a security boundary: a hostile layer containing `../../etc/cron.d/x` must never write outside the rootfs, which is exactly why tar-extraction path traversal is a classic CVE class.

This lesson builds that machinery in pure Go — portable, root-free, and testable on any OS — plus the pure planning functions a real runtime uses before any privileged syscall: which namespaces and cgroup values a spec implies, and how multi-stage Dockerfiles discard builder stages so only the final stage ships.

---

## 2. Core Mental Model

```text
                    container view (one rootfs, one kernel)
  ┌──────────────────────────────────────────────────────────────┐
  │  layer 3  ── overwrite app/config, add .wh.old.txt           │
  │  layer 2  ── opaque dir data/.wh..wh..opq, symlinks          │
  │  layer 1  ── base files: etc/hosts, bin/sh -> dash            │
  └──────────────────────────────────────────────────────────────┘
        │  applied in order onto an empty rootfs directory
        ▼
  rootfs/  etc/hosts   app/config (v2 wins)   data/ (kept, cleared)
           bin/sh -> dash                    old.txt  (deleted, no file)

  namespaces (visibility): pid  mount  ipc  uts  cgroup  net [+ user]
  cgroups    (resources):  memory.max   cpu.weight   pids.max
```

### Namespaces vs VMs

- A **VM** virtualizes hardware and runs a second kernel; isolation is strong but startup and memory costs are high.
- A **namespace** (PID, mount, network, IPC, UTS, user, cgroup) scopes kernel *views*: the process still runs on the host kernel, but sees its own PID 1, mounts, and interfaces. Mount namespaces are what make the assembled rootfs the container's `/`.
- **cgroups** are orthogonal: they cap CPU share, memory bytes, and PIDs. Isolation without limits is still a noisy-neighbour problem.

### Overlay & whiteout semantics

A layer is a tar archive applied onto the accumulated rootfs, in order:

- Regular files overwrite (truncate) earlier versions; directories merge.
- A file named `.wh.<name>` in directory `d` **deletes** `d/<name>` recursively, and is itself never created.
- A file named `.wh..wh..opq` in directory `d` is an *opaque* marker: delete every existing entry of `d` (from lower layers) but keep `d`; entries added later in the same or later layers survive.
- Symlink and hardlink targets are resolved relative to the link's directory (symlink) or the rootfs root (hardlink). Any entry name or link target that is absolute or escapes the rootfs (`../`) fails with `ErrPathTraversal` — nothing may be written outside rootfs.
- Unknown entry types (devices, fifos) are skipped silently rather than failing the merge.

### Specs, limits, and multi-stage builds

`Validate` enforces minimal safe specs: image and command required, never run as `root`/`0`, no negative limits, and `NetworkMode: "host"` rejected (a host network namespace would silently undo net isolation — `""`/`bridge` and `none` both still create a private net namespace, `none` being loopback-only). `NamespaceFlags` and `CgroupContents` are pure functions of the spec: e.g. `MemoryLimitMB: 512` → `memory.max: "536870912"`, zero limits omitted.

A multi-stage Dockerfile runs several `FROM` stages in one file (typically a fat builder stage, then a slim runtime stage). Only artifacts copied via `COPY --from=<stage>` cross into the final stage; the builder stage — compilers, caches, sources — is discarded, which is why final images shrink dramatically.

### Why the tests are portable

Creating real namespaces (`CLONE_NEWNS`, pivot_root) and writing cgroupfs files requires root/CAP_SYS_ADMIN and a Linux host. The deliverable therefore splits the problem: tar merging and spec/dockerfile planning are **pure functions with no such syscalls**, tested with `t.TempDir()` fixtures on any OS, and the namespace/cgroup *planning* they imply is asserted as data. A production runtime would apply those plans privilegedly; the logic under test here needs no privileges at all.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 07-01
```

Open `work/07-01/minicontainer.go` and implement **without** any namespace/cgroup syscalls (Go standard library only):

1. `ApplyLayerTar(layerTarPath, rootfs string) error` — open the tar; clean each entry name and reject absolute/escaping names with `ErrPathTraversal`. `TypeDir` → `MkdirAll` 0755; `TypeReg`/`TypeRegA` → `MkdirAll` parent, write with the entry mode perm (0644 if 0), truncation overwrite; `TypeSymlink` → resolve `Linkname` relative to the link's directory, reject absolute or escaping targets (`ErrPathTraversal`), replace any existing path, then `os.Symlink`; `TypeLink` → clean the target as rootfs-relative, require it inside rootfs and existing (else error), then `os.Link`. Handle whiteouts before type dispatch: `.wh.<name>` deletes `rootfs/<dir>/<name>` recursively and creates nothing; `.wh..wh..opq` deletes all existing entries in its directory but keeps the directory. Unknown types are skipped silently.
2. `MergeLayers(layerTarPaths []string, rootfs string) error` — `MkdirAll(rootfs)`, apply layers in order, abort on the first error wrapped with layer context (`fmt.Errorf("apply layer %q: %w", ...)`, preserving `errors.Is`).
3. `ContainerSpec` (fields `Image`, `Cmd`, `User`, `MemoryLimitMB`, `CPUShares`, `PidsLimit`, `NetworkMode`, `ReadOnlyRootfs`) and `(ContainerSpec) Validate() error` — image/cmd required; `User` `"root"`/`"0"` rejected, empty allowed; negative limits rejected (0 = unset); `NetworkMode` ∈ `""/"bridge"/"none"`. Failures wrap `ErrInvalidSpec`.
4. `NamespaceFlags(s ContainerSpec) []string` — always `pid, mount, ipc, uts, cgroup, net` (bridge and none both create a net namespace); plus `user` iff `User != "" && User != "root"`. Return sorted.
5. `CgroupContents(s ContainerSpec) map[string]string` — `memory.max` = MB×1024×1024 decimal string when `MemoryLimitMB > 0`; `cpu.weight` when `CPUShares > 0`; `pids.max` when `PidsLimit > 0`; omit zero limits.
6. `ParseDockerfile(text string) ([]Stage, error)` with `Instruction{Kind, Args}` and `Stage{Base, Name, Instructions}`, where `Instructions` includes the leading `FROM`. Full-line `#` comments and blank lines are skipped, trailing `\` continuations join physical lines, kinds are uppercased (FROM/RUN/COPY/CMD/USER/EXPOSE/ENV/WORKDIR and any unknown kind kept as-is), `FROM` starts a new stage (`Base` = first non-flag image token, `Name` = optional `AS` alias, case-insensitive). Empty text → empty slice, no error; an instruction before the first `FROM` → error.
7. `CopyFromStages(stages []Stage) []string` — sorted unique stage names referenced by `COPY --from=<name>` that match a defined stage name (numeric indexes and external images excluded).

Run the automated test suite:

```bash
./learn test 07-01
```

---

## 4. Further Reading

- OCI Image Specification — layer media types, whiteout files, and the shared rootfs model (Open Containers Initiative).
- OCI Runtime Specification — namespaces, cgroups, and process specs applied at `create`/`start` time.
- Docker documentation — multi-stage builds guidance (`COPY --from`) and Dockerfile reference.
- `man 7 namespaces` and `man 7 cgroups` — the Linux kernel interfaces behind PID/mount/net/user isolation and cgroup v2 limits.
