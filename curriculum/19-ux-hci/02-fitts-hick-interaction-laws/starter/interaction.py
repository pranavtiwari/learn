"""Lesson 19-02: Fitts/Hick interaction laws analyzer (starter)."""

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
    raise NotImplementedError("TODO: implement fitts_index_of_difficulty")


def predicted_move_time_ms(distance: float, width: float, a_ms: float = 200.0, b_ms: float = 150.0) -> float:
    raise NotImplementedError("TODO: implement predicted_move_time_ms")


def hick_time_ms(n_choices: int, per_bit_ms: float = 150.0) -> float:
    raise NotImplementedError("TODO: implement hick_time_ms")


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
    raise NotImplementedError("TODO: implement analyze_targets")


def analyze_menu(
    name: str,
    options: Sequence[ChoiceOption],
    *,
    disclosure_available: bool = False,
    warn_above: int = 7,
    fail_above: int = 9,
) -> MenuReport:
    raise NotImplementedError("TODO: implement analyze_menu")


def analyze_interface(
    targets: Iterable[Target],
    menus: Iterable[tuple[str, Sequence[ChoiceOption]]],
    *,
    start: tuple[float, float] = (0.0, 0.0),
    min_target_px: float = 24.0,
    disclosure_available: bool = False,
) -> InterfaceReport:
    raise NotImplementedError("TODO: implement analyze_interface")
