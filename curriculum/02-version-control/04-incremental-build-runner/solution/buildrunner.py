"""Lesson 02-04 Reference Solution: Content-Addressed Incremental Builds.

A mini Bazel/Make in memory: build targets form a DAG, each action's
cache key is a digest of its declared sources, command, toolchain,
and its dependencies' cache keys, and outputs live in a
content-addressable store (CAS) keyed by SHA-256 of their content.
"""

from __future__ import annotations

import hashlib
import heapq
import json
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping


class HermeticError(Exception):
    """Raised when an action produces undeclared outputs (or misses some)."""


@dataclass(frozen=True)
class Target:
    """One build action: declared inputs, dependencies, and outputs."""

    name: str
    sources: Mapping[str, bytes]
    deps: tuple[str, ...] = ()
    command: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("target name must be non-empty")
        if not self.outputs:
            raise ValueError("target must declare at least one output")


class ContentAddressableStore:
    """In-memory CAS: content bytes stored under their SHA-256 hex digest."""

    def __init__(self) -> None:
        self._blobs: dict[str, bytes] = {}

    def put(self, content: bytes) -> str:
        """Store ``content`` and return its SHA-256 hex digest."""
        digest = hashlib.sha256(content).hexdigest()
        self._blobs[digest] = content
        return digest

    def get(self, digest: str) -> bytes:
        """Return the bytes for ``digest``; raise KeyError if missing."""
        return self._blobs[digest]

    def __contains__(self, digest: object) -> bool:
        return digest in self._blobs

    def __len__(self) -> int:
        return len(self._blobs)


# An executor produces ONE declared output per call: given the command,
# the effective inputs (flattened name -> bytes), and the output name,
# return that output's content bytes.
Executor = Callable[[tuple[str, ...], dict[str, bytes], str], bytes]


def default_executor(
    command: tuple[str, ...], inputs: dict[str, bytes], output_name: str
) -> bytes:
    """Deterministic fake tool: SHA-256(command, inputs, output_name)."""
    h = hashlib.sha256()
    h.update(repr(command).encode())
    h.update(b"\0")
    for name in sorted(inputs):
        h.update(name.encode())
        h.update(b"\0")
        h.update(inputs[name])
        h.update(b"\0")
    h.update(output_name.encode())
    return h.hexdigest().encode()


def cache_key(
    target: Target,
    dep_keys: Mapping[str, str],
    toolchain: str = "mini-build 1.0",
) -> str:
    """SHA-256 of the canonical JSON describing everything the action reads.

    Raises KeyError if a dependency of ``target`` has no key in
    ``dep_keys`` (its key must be computed first, in topo order).
    """
    payload = {
        "name": target.name,
        "command": list(target.command),
        "toolchain": toolchain,
        "sources": {
            name: hashlib.sha256(content).hexdigest()
            for name, content in target.sources.items()
        },
        "deps": {dep: dep_keys[dep] for dep in target.deps},
    }
    canonical = json.dumps(payload, sort_keys=True).encode()
    return hashlib.sha256(canonical).hexdigest()


def validate_outputs(target: Target, produced: set[str]) -> None:
    """Raise HermeticError unless ``produced`` equals the declared outputs."""
    declared = set(target.outputs)
    if set(produced) != declared:
        missing = sorted(declared - set(produced))
        extra = sorted(set(produced) - declared)
        raise HermeticError(
            f"target {target.name!r} produced outputs mismatch: "
            f"missing={missing} extra={extra}"
        )


@dataclass(frozen=True)
class BuildResult:
    """Outputs per target, plus which targets executed vs. were cached."""

    outputs: dict[str, dict[str, bytes]]
    executed: tuple[str, ...]
    cached: tuple[str, ...]


class BuildRunner:
    """Builds goal targets, caching action outputs in a CAS."""

    def __init__(
        self,
        store: ContentAddressableStore | None = None,
        executor: Executor = default_executor,
        toolchain: str = "mini-build 1.0",
    ) -> None:
        self.store = store if store is not None else ContentAddressableStore()
        self.executor = executor
        self.toolchain = toolchain
        # Action-cache index: artifact key -> content digest in the CAS.
        # Kept on the store object so a new runner sharing the same
        # store still hits artifacts cached by an earlier runner.
        index = getattr(self.store, "_action_cache_index", None)
        if index is None:
            index = {}
            self.store._action_cache_index = index  # type: ignore[attr-defined]
        self._action_cache: dict[str, str] = index

    def build(
        self, targets: Mapping[str, Target], goals: Iterable[str]
    ) -> BuildResult:
        """Build ``goals`` (and only their transitive deps) in topo order.

        Unknown goal or dependency -> KeyError; dependency cycle ->
        ValueError. ``executed``/``cached`` are in execution order.
        """
        # 1. Restrict to the transitive closure of the goals.
        needed: set[str] = set()
        stack: list[str] = []
        for goal in goals:
            if goal not in targets:
                raise KeyError(goal)
            stack.append(goal)
        while stack:
            name = stack.pop()
            if name in needed:
                continue
            needed.add(name)
            for dep in targets[name].deps:
                if dep not in targets:
                    raise KeyError(dep)
                if dep not in needed:
                    stack.append(dep)

        # 2. Deterministic topological order: Kahn + sorted ready heap.
        indegree = {n: 0 for n in needed}
        dependents: dict[str, list[str]] = {n: [] for n in needed}
        for n in needed:
            for dep in targets[n].deps:
                if dep in needed:
                    indegree[n] += 1
                    dependents[dep].append(n)
        ready = [n for n in needed if indegree[n] == 0]
        heapq.heapify(ready)
        order: list[str] = []
        while ready:
            n = heapq.heappop(ready)
            order.append(n)
            for child in dependents[n]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    heapq.heappush(ready, child)
        if len(order) != len(needed):
            cyclic = sorted(needed - set(order))
            raise ValueError(f"dependency cycle involving: {cyclic}")

        # 3. Execute in topo order, consulting the action cache per output.
        outputs: dict[str, dict[str, bytes]] = {}
        dep_keys: dict[str, str] = {}
        executed: list[str] = []
        cached: list[str] = []
        for name in order:
            target = targets[name]
            key = cache_key(target, dep_keys, self.toolchain)
            dep_keys[name] = key

            # Effective inputs: dep outputs in deps order, then own
            # sources override any same-named dep output.
            effective: dict[str, bytes] = {}
            for dep in target.deps:
                effective.update(outputs[dep])
            effective.update(dict(target.sources))

            produced: dict[str, bytes] = {}
            hit_all = True
            for out_name in target.outputs:
                artifact_key = hashlib.sha256(
                    f"{key}:{out_name}".encode()
                ).hexdigest()
                content_digest = self._action_cache.get(artifact_key)
                if content_digest is not None and content_digest in self.store:
                    produced[out_name] = self.store.get(content_digest)
                else:
                    hit_all = False
                    # Executor gets a fresh copy: it cannot mutate the
                    # runner's view (or another output's input view).
                    content = self.executor(
                        target.command, dict(effective), out_name
                    )
                    digest = self.store.put(content)
                    self._action_cache[artifact_key] = digest
                    produced[out_name] = content

            # The per-output executor can only produce declared outputs,
            # but validate anyway: the contract is checked, not assumed.
            validate_outputs(target, set(produced))
            outputs[name] = produced
            (cached if hit_all else executed).append(name)

        return BuildResult(
            outputs=outputs,
            executed=tuple(executed),
            cached=tuple(cached),
        )
