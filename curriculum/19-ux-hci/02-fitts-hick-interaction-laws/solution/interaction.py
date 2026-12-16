"""Lesson 19-02: Fitts/Hick interaction laws analyzer (solution)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence


def _finite(value: float, name: str) -> float:
    v = float(value)
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return v


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        for f in ("x", "y", "width", "height"):
            v = _finite(getattr(self, f), f)
            if v < 0:
                raise ValueError(f"{f} must be >= 0, got {v}")
            object.__setattr__(self, f, v)

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.width / 2.0, self.y + self.height / 2.0)


@dataclass(frozen=True)
class Target:
    id: str
    rect: Rect
    label: str | None
    visible: bool = True
    kind: str = "button"

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("target id must be a non-empty string")
        if self.rect.width <= 0 or self.rect.height <= 0:
            raise ValueError("target rect must have positive width and height")


@dataclass(frozen=True)
class TargetReport:
    target_id: str
    label: str | None
    distance_px: float
    effective_width_px: float
    index_of_difficulty: float
    predicted_ms: float
    violations: tuple[str, ...]


@dataclass(frozen=True)
class ChoiceOption:
    label: str | None
    visible: bool = True
    icon_only: bool = False


@dataclass(frozen=True)
class MenuReport:
    name: str
    visible_choices: int
    hidden_choices: int
    hick_ms: float
    violations: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class InterfaceReport:
    target_reports: tuple[TargetReport, ...]
    menu_reports: tuple[MenuReport, ...]
    violations: tuple[str, ...]
    slowest_target_id: str | None
    passed: bool


def fitts_index_of_difficulty(distance: float, width: float) -> float:
    d = _finite(distance, "distance")
    w = _finite(width, "width")
    if d < 0:
        raise ValueError("distance must be >= 0")
    if w <= 0:
        raise ValueError("width must be > 0")
    return math.log2(d / w + 1.0)


def predicted_move_time_ms(distance: float, width: float, a_ms: float = 200.0, b_ms: float = 150.0) -> float:
    a = _finite(a_ms, "a_ms")
    b = _finite(b_ms, "b_ms")
    if a < 0 or b < 0:
        raise ValueError("a_ms and b_ms must be >= 0")
    return a + b * fitts_index_of_difficulty(distance, width)


def hick_time_ms(n_choices: int, per_bit_ms: float = 150.0) -> float:
    if isinstance(n_choices, bool) or not isinstance(n_choices, int):
        raise ValueError("n_choices must be an int")
    if n_choices < 1:
        raise ValueError("n_choices must be >= 1")
    per = _finite(per_bit_ms, "per_bit_ms")
    if per < 0:
        raise ValueError("per_bit_ms must be >= 0")
    return per * math.log2(n_choices + 1)


def _blank(label: str | None) -> bool:
    return label is None or not str(label).strip()


def analyze_targets(
    targets: Iterable[Target],
    start: tuple[float, float] = (0.0, 0.0),
    *,
    min_target_px: float = 24.0,
    a_ms: float = 200.0,
    b_ms: float = 150.0,
) -> list[TargetReport]:
    sx, sy = _finite(start[0], "start.x"), _finite(start[1], "start.y")
    min_px = _finite(min_target_px, "min_target_px")
    if min_px < 0:
        raise ValueError("min_target_px must be >= 0")
    reports: list[TargetReport] = []
    for t in targets:
        cx, cy = t.rect.center
        dist = math.hypot(cx - sx, cy - sy)
        eff = min(t.rect.width, t.rect.height)
        idx = fitts_index_of_difficulty(dist, eff)
        mt = predicted_move_time_ms(dist, eff, a_ms=a_ms, b_ms=b_ms)
        violations: list[str] = []
        if not t.visible:
            violations.append("hidden-target")
        elif _blank(t.label):
            violations.append("unlabeled-target")
        if eff < min_px:
            violations.append("too-small")
        reports.append(
            TargetReport(
                target_id=t.id,
                label=t.label,
                distance_px=dist,
                effective_width_px=eff,
                index_of_difficulty=idx,
                predicted_ms=mt,
                violations=tuple(violations),
            )
        )
    return reports


def analyze_menu(
    name: str,
    options: Sequence[ChoiceOption],
    *,
    disclosure_available: bool = False,
    warn_above: int = 7,
    fail_above: int = 9,
) -> MenuReport:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("menu name must be a non-empty string")
    if warn_above < 0 or fail_above < warn_above:
        raise ValueError("require 0 <= warn_above <= fail_above")
    visible = [o for o in options if o.visible]
    hidden = [o for o in options if not o.visible]
    violations: list[str] = []
    warnings: list[str] = []
    if not visible:
        violations.append("no-visible-choices")
        hick = 0.0
    else:
        hick = hick_time_ms(len(visible))
    for o in visible:
        if _blank(o.label):
            violations.append("unlabeled-choice")
            if o.icon_only:
                violations.append("icon-only-without-label")
    if hidden and not disclosure_available:
        violations.append("hidden-options-without-disclosure")
    if len(visible) > fail_above:
        violations.append("exceeds-working-memory")
    elif len(visible) > warn_above:
        warnings.append("working-memory-load")
    return MenuReport(
        name=name,
        visible_choices=len(visible),
        hidden_choices=len(hidden),
        hick_ms=hick,
        violations=tuple(violations),
        warnings=tuple(warnings),
    )


def analyze_interface(
    targets: Iterable[Target],
    menus: Iterable[tuple[str, Sequence[ChoiceOption]]],
    *,
    start: tuple[float, float] = (0.0, 0.0),
    min_target_px: float = 24.0,
    disclosure_available: bool = False,
) -> InterfaceReport:
    treports = tuple(analyze_targets(list(targets), start=start, min_target_px=min_target_px))
    mreports = tuple(
        analyze_menu(name, opts, disclosure_available=disclosure_available) for name, opts in menus
    )
    violations: list[str] = []
    for r in treports:
        violations.extend(f"target:{r.target_id}:{v}" for v in r.violations)
    for r in mreports:
        violations.extend(f"menu:{r.name}:{v}" for v in r.violations)
    slowest = None
    if treports:
        slowest = max(treports, key=lambda r: r.predicted_ms).target_id
    return InterfaceReport(
        target_reports=treports,
        menu_reports=mreports,
        violations=tuple(violations),
        slowest_target_id=slowest,
        passed=not violations,
    )
