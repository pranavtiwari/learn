"""Lesson 08-07 Starter: Sandboxing, Supply Chain & STRIDE.

Implement every stub below.  Stdlib only; network fetch and command
execution are simulated (see README.md), never real.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any


class PermissionDenied(PermissionError):
    """Raised when a plugin attempts an operation its Capabilities deny."""


@dataclass(frozen=True)
class Capabilities:
    """Least-privilege tokens: path prefixes for fs, host/command allowlists."""

    filesystem_read: frozenset[str] = frozenset()
    filesystem_write: frozenset[str] = frozenset()
    network: bool = False
    allowed_hosts: frozenset[str] | None = None
    subprocess: bool = False
    allowed_commands: frozenset[str] | None = None
    env: frozenset[str] = frozenset()


class SandboxContext:
    """The only handle a plugin receives.  Created by run_plugin."""

    def __init__(
        self,
        capabilities: Capabilities,
        fs: Mapping[str, bytes] | None = None,
        fetcher: Callable[[str], bytes] | None = None,
    ) -> None:
        self.capabilities = capabilities
        self._fs: dict[str, bytes] = dict(fs) if fs is not None else {}
        self._fetcher = fetcher
        self.writes: dict[str, bytes] = {}

    def read_file(self, path: str) -> bytes:
        """Permission-check (prefix match), then return in-memory bytes."""
        raise NotImplementedError("TODO: implement read_file")

    def write_file(self, path: str, data: bytes) -> None:
        """Permission-check (prefix match), then record into self.writes."""
        raise NotImplementedError("TODO: implement write_file")

    def fetch(self, url: str) -> bytes:
        """Simulated fetch: network flag, http/https scheme, case-insensitive allowed_hosts."""
        raise NotImplementedError("TODO: implement fetch")

    def run_command(self, argv: Sequence[str]) -> tuple[str, ...]:
        """Simulated execution: subprocess flag, reject bare str/bytes, allowed_commands; return tuple(argv)."""
        raise NotImplementedError("TODO: implement run_command")

    def get_env(self, name: str) -> str:
        """Return os.environ[name] only if name is in Capabilities.env."""
        raise NotImplementedError("TODO: implement get_env")


def run_plugin(
    fn: Callable[[SandboxContext], Any],
    capabilities: Capabilities,
    fs: Mapping[str, bytes] | None = None,
    fetcher: Callable[[str], bytes] | None = None,
) -> tuple[Any, dict[str, bytes]]:
    """Construct a SandboxContext, call fn(ctx), return (result, ctx.writes copy)."""
    raise NotImplementedError("TODO: implement run_plugin")


def sha256_digest(data: bytes) -> str:
    """Hex SHA-256 digest of data."""
    raise NotImplementedError("TODO: implement sha256_digest")


def verify_lockfile(
    lockfile: Mapping[str, Mapping[str, str]],
    artifacts: Mapping[str, bytes],
) -> list[str]:
    """Sorted error strings: missing:/malformed-integrity: (sha256-<64 lowercase hex>)/digest-mismatch:/unlocked:."""
    raise NotImplementedError("TODO: implement verify_lockfile")


class AttestationError(ValueError):
    """Raised when an attestation token is malformed or fails verification."""


def build_provenance(
    subject_name: str,
    subject_digest: str,
    builder: str,
    materials: Mapping[str, str],
) -> dict[str, Any]:
    """Build the SLSA v0.2-style provenance payload (see README)."""
    raise NotImplementedError("TODO: implement build_provenance")


def canonical_json(obj: Any) -> bytes:
    """json.dumps(sort_keys=True, separators=(",", ":")).encode()."""
    raise NotImplementedError("TODO: implement canonical_json")


def sign_attestation(payload: Mapping[str, Any], key: bytes) -> str:
    """b64url(canonical_json) + "." + hmac_sha256_hex(key, canonical_json)."""
    raise NotImplementedError("TODO: implement sign_attestation")


def verify_attestation(token: str, key: bytes) -> dict[str, Any]:
    """Decode, recompute HMAC, compare_digest; AttestationError on any failure."""
    raise NotImplementedError("TODO: implement verify_attestation")


def verify_provenance(
    payload: Mapping[str, Any],
    artifacts: Mapping[str, bytes],
) -> list[str]:
    """Sorted _type/subject-/material- validation and missing/mismatch error strings."""
    raise NotImplementedError("TODO: implement verify_provenance")


@dataclass
class Component:
    name: str
    kind: str


@dataclass
class DataFlow:
    source: str
    dest: str
    data: str = ""


@dataclass
class Architecture:
    """Components (name -> kind), data flows, and trust boundaries."""

    components: dict[str, str]
    flows: list[DataFlow] = field(default_factory=list)
    boundaries: dict[str, set[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for flow in self.flows:
            if flow.source not in self.components:
                raise ValueError(f"unknown flow source: {flow.source}")
            if flow.dest not in self.components:
                raise ValueError(f"unknown flow dest: {flow.dest}")
        for boundary, members in self.boundaries.items():
            for member in members:
                if member not in self.components:
                    raise ValueError(
                        f"boundary {boundary!r} contains unknown component: {member}"
                    )

    def kind_of(self, name: str) -> str:
        return self.components[name]


def kind_of(arch: Architecture, name: str) -> str:
    """Kind of component *name* in *arch*."""
    return arch.components[name]


@dataclass(frozen=True)
class Threat:
    category: str
    element: str
    flow_index: int | None
    description: str


def stride_threats(arch: Architecture) -> list[Threat]:
    """Enumerate STRIDE threats in deterministic category/flow/element order."""
    raise NotImplementedError("TODO: implement stride_threats")


def unmitigated_threats(
    threats: list[Threat],
    mitigations: Mapping[tuple[str, str], str],
) -> list[Threat]:
    """Keep threats whose (category, element) is not a key in mitigations."""
    raise NotImplementedError("TODO: implement unmitigated_threats")
