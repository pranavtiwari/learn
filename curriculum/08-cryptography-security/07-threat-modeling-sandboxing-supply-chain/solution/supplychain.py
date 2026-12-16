"""Lesson 08-07 Reference Solution: Sandboxing, Supply Chain & STRIDE.

Only the Python standard library is used.  Network fetches and subprocess
execution here are *simulated*: no socket is opened and no process is spawned.
The HMAC signature on an attestation is a stand-in for a real asymmetric
signing scheme (e.g. Sigstore / SLSA provenance signed by a builder key);
it demonstrates tamper-evidence, not production key management.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import posixpath
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# Capability sandbox
# ---------------------------------------------------------------------------


class PermissionDenied(PermissionError):
    """Raised when a plugin attempts an operation its Capabilities deny."""


@dataclass(frozen=True)
class Capabilities:
    """Least-privilege tokens handed to a plugin.

    Filesystem entries are *path prefixes*: a prefix ``p`` allows a path when
    ``path == p`` or ``path`` starts with ``p.rstrip("/") + "/"``.  The prefix
    ``"/"`` therefore matches every absolute path, while ``"/data"`` allows
    ``"/data"`` and ``"/data/file"`` but never the sibling ``"/data-evil/x"``.
    ``allowed_hosts=None`` means "any host" (still requires ``network=True``);
    ``allowed_commands=None`` means "any argv[0]" (still requires
    ``subprocess=True``).
    """

    filesystem_read: frozenset[str] = frozenset()
    filesystem_write: frozenset[str] = frozenset()
    network: bool = False
    allowed_hosts: frozenset[str] | None = None
    subprocess: bool = False
    allowed_commands: frozenset[str] | None = None
    env: frozenset[str] = frozenset()


def _prefix_matches(prefix: str, path: str) -> bool:
    if not prefix or not path or not prefix.startswith("/") or not path.startswith("/"):
        return False
    norm_prefix = posixpath.normpath(prefix)
    norm_path = posixpath.normpath(path)
    if norm_prefix == "/":
        return True
    return norm_path == norm_prefix or norm_path.startswith(norm_prefix + "/")


def _any_prefix_matches(prefixes: frozenset[str], path: str) -> bool:
    return any(_prefix_matches(p, path) for p in prefixes)


class SandboxContext:
    """The only handle a plugin receives.  Created by :func:`run_plugin`."""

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
        """Return in-memory bytes for *path* if read is permitted.

        Permission is checked before existence, so a denied path raises
        :class:`PermissionDenied` even when the file is also missing.
        """
        if not _any_prefix_matches(self.capabilities.filesystem_read, path):
            raise PermissionDenied(f"read denied: {path}")
        try:
            return self._fs[path]
        except KeyError:
            raise FileNotFoundError(path) from None

    def write_file(self, path: str, data: bytes) -> None:
        """Record *data* under *path* (retrievable via :attr:`writes`)."""
        if not _any_prefix_matches(self.capabilities.filesystem_write, path):
            raise PermissionDenied(f"write denied: {path}")
        self.writes[path] = data

    def fetch(self, url: str) -> bytes:
        """Simulated network fetch.

        Requires ``network=True`` and an ``http`` or ``https`` URL with a
        non-empty hostname.  When ``allowed_hosts`` is not ``None`` the
        URL's host must match case-insensitively.  If a ``fetcher`` was
        injected into :func:`run_plugin` it is called with the URL and its
        bytes returned; otherwise ``b""`` is returned.  No real network
        traffic occurs.
        """
        if not self.capabilities.network:
            raise PermissionDenied("network disabled")
        parsed = urlparse(url)
        if parsed.scheme.lower() not in ("http", "https"):
            raise PermissionDenied(f"scheme not allowed: {parsed.scheme!r}")
        host = parsed.hostname
        if not host:
            raise PermissionDenied("URL has no hostname")
        if self.capabilities.allowed_hosts is not None:
            allowed = {h.lower() for h in self.capabilities.allowed_hosts}
            if host.lower() not in allowed:
                raise PermissionDenied(f"host not allowed: {host}")
        if self._fetcher is not None:
            return self._fetcher(url)
        return b""

    def run_command(self, argv: Sequence[str]) -> tuple[str, ...]:
        """Simulated command execution: returns ``tuple(argv)`` verbatim.

        Requires ``subprocess=True`` and, when ``allowed_commands`` is not
        ``None``, ``argv[0]`` must be in it.  Bare ``str``/``bytes`` inputs
        are rejected with ``TypeError``.  No process is ever spawned.
        """
        if not self.capabilities.subprocess:
            raise PermissionDenied("subprocess disabled")
        if isinstance(argv, (str, bytes, bytearray)):
            raise TypeError("argv must be a sequence of arguments, not str or bytes")
        if len(argv) == 0:
            raise PermissionDenied("empty argv")
        if (
            self.capabilities.allowed_commands is not None
            and argv[0] not in self.capabilities.allowed_commands
        ):
            raise PermissionDenied(f"command not allowed: {argv[0]}")
        return tuple(argv)

    def get_env(self, name: str) -> str:
        """Return ``os.environ[name]`` only if *name* is allowlisted."""
        if name not in self.capabilities.env:
            raise PermissionDenied(f"env var not allowed: {name}")
        return os.environ.get(name, "")


def run_plugin(
    fn: Callable[[SandboxContext], Any],
    capabilities: Capabilities,
    fs: Mapping[str, bytes] | None = None,
    fetcher: Callable[[str], bytes] | None = None,
) -> tuple[Any, dict[str, bytes]]:
    """Run *fn* with a fresh :class:`SandboxContext`.

    Returns ``(result, writes)`` where *writes* is a copy of the context's
    recorded writes.  Any exception raised by *fn* (including
    :class:`PermissionDenied`) propagates to the caller.
    """
    ctx = SandboxContext(capabilities, fs=fs, fetcher=fetcher)
    result = fn(ctx)
    return result, dict(ctx.writes)


# ---------------------------------------------------------------------------
# Lockfile verification
# ---------------------------------------------------------------------------


_SHA256_INTEGRITY_RE = re.compile(r"^sha256-[0-9a-f]{64}$")
_B64U_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_SLSA_V02_TYPE = "https://slsa.dev/provenance/v0.2"


def sha256_digest(data: bytes) -> str:
    """Hex SHA-256 digest of *data*."""
    return hashlib.sha256(data).hexdigest()


def verify_lockfile(
    lockfile: Mapping[str, Mapping[str, str]],
    artifacts: Mapping[str, bytes],
) -> list[str]:
    """Check *artifacts* against *lockfile* integrity digests.

    Returns a sorted list of error strings (empty means OK).  Per locked
    package at most one error is produced, checked in this order:
    ``missing:<pkg>`` (no artifact), ``malformed-integrity:<pkg>``
    (integrity is not ``"sha256-"`` followed by 64 lowercase hex chars),
    then ``digest-mismatch:<pkg>``.  Artifacts absent from the lockfile
    produce ``unlocked:<name>``.
    """
    errors: list[str] = []
    for pkg, entry in lockfile.items():
        if pkg not in artifacts:
            errors.append(f"missing:{pkg}")
            continue
        integrity = entry.get("integrity", "") if isinstance(entry, Mapping) else ""
        if not isinstance(integrity, str) or not _SHA256_INTEGRITY_RE.fullmatch(integrity):
            errors.append(f"malformed-integrity:{pkg}")
            continue
        if integrity[len("sha256-"):] != sha256_digest(artifacts[pkg]):
            errors.append(f"digest-mismatch:{pkg}")
    for name in artifacts:
        if name not in lockfile:
            errors.append(f"unlocked:{name}")
    return sorted(errors)


# ---------------------------------------------------------------------------
# SLSA-style provenance attestation (HMAC stand-in signature)
# ---------------------------------------------------------------------------


class AttestationError(ValueError):
    """Raised when an attestation token is malformed or fails verification."""


def build_provenance(
    subject_name: str,
    subject_digest: str,
    builder: str,
    materials: Mapping[str, str],
) -> dict[str, Any]:
    """Build an SLSA v0.2-style provenance payload (materials sorted by URI)."""
    return {
        "_type": "https://slsa.dev/provenance/v0.2",
        "subject": [
            {"name": subject_name, "digest": {"sha256": subject_digest}}
        ],
        "builder": {"id": builder},
        "invocation": {"configSource": {}, "parameters": {}},
        "materials": [
            {"uri": uri, "digest": {"sha256": dg}}
            for uri, dg in sorted(materials.items())
        ],
    }


def canonical_json(obj: Any) -> bytes:
    """Deterministic JSON: sorted keys, compact separators, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    if not _B64U_RE.fullmatch(text):
        raise ValueError("invalid base64url encoding")
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def sign_attestation(payload: Mapping[str, Any], key: bytes) -> str:
    """Return ``b64url(canonical_json) + "." + hmac_sha256_hex``.

    The HMAC hex digest (over the exact canonical-JSON bytes) is a stand-in
    for an asymmetric signature over the provenance payload.
    """
    raw = canonical_json(payload)
    sig = hmac.new(key, raw, hashlib.sha256).hexdigest()
    return f"{_b64u_encode(raw)}.{sig}"


def verify_attestation(token: str, key: bytes) -> dict[str, Any]:
    """Verify *token* with *key* and return the decoded payload dict.

    Raises :class:`AttestationError` on any malformed input or signature
    mismatch (compared with :func:`hmac.compare_digest`).
    """
    if not isinstance(token, str) or token.count(".") != 1:
        raise AttestationError("malformed attestation token")
    b64_payload, sig = token.split(".", 1)
    try:
        raw = _b64u_decode(b64_payload)
    except (binascii.Error, ValueError) as exc:
        raise AttestationError("malformed attestation payload encoding") from exc
    expected = hmac.new(key, raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise AttestationError("attestation signature mismatch")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise AttestationError("malformed attestation payload") from exc
    if not isinstance(payload, dict):
        raise AttestationError("attestation payload is not an object")
    return payload


def verify_provenance(
    payload: Mapping[str, Any],
    artifacts: Mapping[str, bytes],
) -> list[str]:
    """Check provenance ``_type``, structure, and digests against *artifacts*.

    Subject and material names/URIs are looked up directly as keys in
    *artifacts*.  Returns a sorted list of errors (empty means OK),
    including ``invalid-provenance-type``, ``subject-empty``,
    ``subject-invalid``, ``subject-invalid-digest:<name>``,
    ``subject-missing:<name>`` / ``subject-mismatch:<name>``,
    ``materials-invalid``, ``material-invalid``,
    ``material-invalid-digest:<uri>``, and
    ``material-missing:<uri>`` / ``material-mismatch:<uri>``.
    """
    errors: list[str] = []
    if payload.get("_type") != _SLSA_V02_TYPE:
        errors.append("invalid-provenance-type")

    subjects = payload.get("subject")
    if (
        not isinstance(subjects, Sequence)
        or isinstance(subjects, (str, bytes))
        or len(subjects) == 0
    ):
        errors.append("subject-empty")
    else:
        for entry in subjects:
            if not isinstance(entry, Mapping):
                errors.append("subject-invalid")
                continue
            name = entry.get("name")
            if not isinstance(name, str) or not name:
                errors.append("subject-invalid")
                continue
            digest_map = entry.get("digest")
            digest = digest_map.get("sha256") if isinstance(digest_map, Mapping) else None
            if not isinstance(digest, str) or not digest:
                errors.append(f"subject-invalid-digest:{name}")
            elif name not in artifacts:
                errors.append(f"subject-missing:{name}")
            elif sha256_digest(artifacts[name]) != digest:
                errors.append(f"subject-mismatch:{name}")

    materials = payload.get("materials")
    if materials is not None:
        if not isinstance(materials, Sequence) or isinstance(materials, (str, bytes)):
            errors.append("materials-invalid")
        else:
            for entry in materials:
                if not isinstance(entry, Mapping):
                    errors.append("material-invalid")
                    continue
                uri = entry.get("uri")
                if not isinstance(uri, str) or not uri:
                    errors.append("material-invalid")
                    continue
                digest_map = entry.get("digest")
                digest = digest_map.get("sha256") if isinstance(digest_map, Mapping) else None
                if not isinstance(digest, str) or not digest:
                    errors.append(f"material-invalid-digest:{uri}")
                elif uri not in artifacts:
                    errors.append(f"material-missing:{uri}")
                elif sha256_digest(artifacts[uri]) != digest:
                    errors.append(f"material-mismatch:{uri}")

    return sorted(errors)


# ---------------------------------------------------------------------------
# STRIDE threat modeling over a data-flow architecture
# ---------------------------------------------------------------------------


@dataclass
class Component:
    name: str
    kind: str  # free-form: "external", "api", "service", "store", "db", "log", "admin", ...


@dataclass
class DataFlow:
    source: str
    dest: str
    data: str = ""


@dataclass
class Architecture:
    """Components (name -> kind), data flows, and trust boundaries.

    ``boundaries`` maps a boundary name to the set of component names inside
    it.  Flow endpoints and boundary members must be declared components.
    """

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
    category: str  # one of the six STRIDE categories
    element: str  # component name (destination for flow-based categories)
    flow_index: int | None  # index into Architecture.flows, None for component threats
    description: str


_CATEGORY_ORDER = (
    "Spoofing",
    "Tampering",
    "Repudiation",
    "Information Disclosure",
    "Denial of Service",
    "Elevation of Privilege",
)
_SENSITIVE_WORDS = ("secret", "password", "token", "credential")
_TAMPER_TARGET_KINDS = {"store", "db", "log"}


def _crosses_boundary(arch: Architecture, flow: DataFlow) -> bool:
    """True if some boundary contains exactly one of source/dest."""
    return any(
        (flow.source in members) != (flow.dest in members)
        for members in arch.boundaries.values()
    )


def stride_threats(arch: Architecture) -> list[Threat]:
    """Enumerate STRIDE threats for *arch*, deterministically ordered.

    Ordering: STRIDE category order (Spoofing, Tampering, Repudiation,
    Information Disclosure, Denial of Service, Elevation of Privilege),
    then ``flow_index`` (``None`` sorts first), then element, then
    description.  For flow-based categories ``element`` is the flow's
    destination component; for Repudiation it is the component itself.

    Rules (per flow / component):
    - Spoofing: source outside boundary B, dest inside B — one per
      (flow, boundary).
    - Tampering: dest kind in {"store","db","log"} and the flow crosses a
      boundary (exactly one endpoint inside some boundary).
    - Repudiation: api/service component with >=1 incoming flow and no
      outgoing flow to a "log" component.
    - Information Disclosure: source inside a boundary, dest outside it,
      and flow data contains secret/password/token/credential
      (case-insensitive) — one per flow.
    - Denial of Service: "external" component flows into an "api"
      component — one per flow.
    - Elevation of Privilege: dest kind "admin", source kind != "admin".
    """
    threats: list[Threat] = []

    for idx, flow in enumerate(arch.flows):
        src_kind = arch.kind_of(flow.source)
        dst_kind = arch.kind_of(flow.dest)

        # Spoofing — inbound crossing into each boundary containing dest.
        for boundary in sorted(arch.boundaries):
            members = arch.boundaries[boundary]
            if flow.source not in members and flow.dest in members:
                threats.append(
                    Threat(
                        category="Spoofing",
                        element=flow.dest,
                        flow_index=idx,
                        description=(
                            f"{flow.source} outside boundary {boundary} "
                            f"flows into {flow.dest}; identity of source "
                            f"is unauthenticated at the boundary"
                        ),
                    )
                )

        # Tampering — persistent dest reached across a boundary.
        if dst_kind in _TAMPER_TARGET_KINDS and _crosses_boundary(arch, flow):
            threats.append(
                Threat(
                    category="Tampering",
                    element=flow.dest,
                    flow_index=idx,
                    description=(
                        f"{flow.source} -> {flow.dest} crosses a trust "
                        f"boundary into a {dst_kind}; payload integrity "
                        f"is at risk in transit"
                    ),
                )
            )

        # Information Disclosure — sensitive data leaving a boundary.
        lowered = flow.data.lower()
        if any(word in lowered for word in _SENSITIVE_WORDS):
            leaking = sorted(
                b
                for b, members in arch.boundaries.items()
                if flow.source in members and flow.dest not in members
            )
            if leaking:
                threats.append(
                    Threat(
                        category="Information Disclosure",
                        element=flow.dest,
                        flow_index=idx,
                        description=(
                            f"sensitive data flows from {flow.source} "
                            f"(inside {leaking[0]}) to {flow.dest} outside "
                            f"the boundary"
                        ),
                    )
                )

        # Denial of Service — public external surface on an api component.
        if dst_kind == "api" and src_kind == "external":
            threats.append(
                Threat(
                    category="Denial of Service",
                    element=flow.dest,
                    flow_index=idx,
                    description=(
                        f"external {flow.source} reaches api {flow.dest} "
                        f"directly; unauthenticated flood surface"
                    ),
                )
            )

        # Elevation of Privilege — non-admin source reaching an admin dest.
        if dst_kind == "admin" and src_kind != "admin":
            threats.append(
                Threat(
                    category="Elevation of Privilege",
                    element=flow.dest,
                    flow_index=idx,
                    description=(
                        f"{flow.source} ({src_kind}) reaches admin "
                        f"{flow.dest}; privileged surface exposed to "
                        f"non-admin actors"
                    ),
                )
            )

    # Repudiation — api/service actors with no audit-log trail.
    for name in sorted(arch.components):
        if arch.components[name] not in ("api", "service"):
            continue
        has_incoming = any(f.dest == name for f in arch.flows)
        has_log_outgoing = any(
            f.source == name and arch.kind_of(f.dest) == "log" for f in arch.flows
        )
        if has_incoming and not has_log_outgoing:
            threats.append(
                Threat(
                    category="Repudiation",
                    element=name,
                    flow_index=None,
                    description=(
                        f"{name} ({arch.components[name]}) handles requests "
                        f"but logs nothing to a log component; actions "
                        f"can be denied"
                    ),
                )
            )

    rank = {cat: i for i, cat in enumerate(_CATEGORY_ORDER)}
    threats.sort(
        key=lambda t: (
            rank[t.category],
            -1 if t.flow_index is None else t.flow_index,
            t.element,
            t.description,
        )
    )
    return threats


def unmitigated_threats(
    threats: list[Threat],
    mitigations: Mapping[tuple[str, str], str],
) -> list[Threat]:
    """Keep threats whose ``(category, element)`` has no mitigation recorded.

    *mitigations* maps ``(category, element)`` to a free-form mitigation
    description; presence of the key marks every threat for that pair as
    addressed.  Input order is preserved.
    """
    return [t for t in threats if (t.category, t.element) not in mitigations]
