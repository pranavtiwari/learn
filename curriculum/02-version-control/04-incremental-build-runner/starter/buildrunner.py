"""Lesson 02-04: Content-Addressed Incremental Build Runner.

A mini Bazel/Make in memory: build targets form a DAG, each action's
cache key is a digest of its declared sources, command, toolchain,
and its dependencies' cache keys, and outputs live in a
content-addressable store (CAS) keyed by SHA-256 of their content.
"""

from __future__ import annotations

import hashlib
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
        raise NotImplementedError("TODO: implement put")

    def get(self, digest: str) -> bytes:
        """Return the bytes for ``digest``; raise KeyError if missing."""
        raise NotImplementedError("TODO: implement get")

    def __contains__(self, digest: object) -> bool:
        raise NotImplementedError("TODO: implement __contains__")

    def __len__(self) -> int:
        raise NotImplementedError("TODO: implement __len__")


# An executor produces ONE declared output per call: given the command,
# the effective inputs (flattened name -> bytes), and the output name,
# return that output's content bytes.
Executor = Callable[[tuple[str, ...], dict[str, bytes], str], bytes]


def default_executor(
    command: tuple[str, ...], inputs: dict[str, bytes], output_name: str
) -> bytes:
    """Deterministic fake tool: SHA-256(command, inputs, output_name)."""
    raise NotImplementedError("TODO: implement default_executor")


def cache_key(
    target: Target,
    dep_keys: Mapping[str, str],
    toolchain: str = "mini-build 1.0",
) -> str:
    """SHA-256 of the canonical JSON describing everything the action reads."""
    raise NotImplementedError("TODO: implement cache_key")


def validate_outputs(target: Target, produced: set[str]) -> None:
    """Raise HermeticError unless ``produced`` equals the declared outputs."""
    raise NotImplementedError("TODO: implement validate_outputs")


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
        raise NotImplementedError("TODO: implement build")
