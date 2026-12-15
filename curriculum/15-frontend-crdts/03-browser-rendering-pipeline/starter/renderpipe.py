"""Lesson 15-03: Browser Rendering Pipeline -- layout, paint, frame budget.

Starter: the data model (``Style``/``Box``/``Rect``/``PaintOp``/
``FrameEvent``/``FrameReport``) is given, including validation.
Implement ``layout_box``, ``build_display_list``, ``RenderTree`` and
the frame profiler functions below.

Geometry conventions (see README for the full spec):

* A ``Rect`` is the **padding box** (content + padding), positioned
  after the box's own margin offset.  Outer size = rect size +
  ``2 * margin``.
* ``Style.width``/``height`` are content-box sizes; auto content
  width = ``available_width - 2*margin - 2*padding`` clamped at 0.
* Block children stack vertically; flex (row) children without an
  explicit width get content width 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

FRAME_BUDGET_MS = 16.6

_DISPLAYS = ("block", "flex")
_INVALIDATION_KINDS = ("layout", "paint", "style")
_PAINT_KINDS = ("background", "text")
_EVENT_KINDS = ("style_write", "layout_read", "paint")


def _require_non_negative(name: str, value: int | None) -> None:
    if value is not None and value < 0:
        raise ValueError(f"{name} must be >= 0, got {value!r}")


@dataclass(frozen=True)
class Style:
    """Uniform box-model style. ``width``/``height`` are content-box."""

    width: int | None = None
    height: int | None = None
    padding: int = 0
    margin: int = 0
    display: str = "block"

    def __post_init__(self) -> None:
        if self.display not in _DISPLAYS:
            raise ValueError(f"display must be one of {_DISPLAYS}, got {self.display!r}")
        _require_non_negative("width", self.width)
        _require_non_negative("height", self.height)
        _require_non_negative("padding", self.padding)
        _require_non_negative("margin", self.margin)


@dataclass
class Box:
    """A node in the render tree (mutable: tests restyle boxes in place)."""

    id: str
    style: Style = Style()
    children: list[Box] = field(default_factory=list)
    text: str | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("Box id must be a non-empty string")


@dataclass(frozen=True)
class Rect:
    """Padding-box rectangle: ``width``/``height`` include padding."""

    x: int
    y: int
    width: int
    height: int


def layout_box(
    box: Box,
    available_width: int,
    origin_x: int = 0,
    origin_y: int = 0,
) -> dict[str, Rect]:
    """Lay out ``box`` and its subtree; return ``{box_id: Rect}``.

    ``available_width`` is the parent's content width.  ``origin_x``/
    ``origin_y`` is where the parent places this box's margin box.
    """
    raise NotImplementedError("TODO: implement layout_box")


@dataclass(frozen=True)
class PaintOp:
    """One display-list operation: paint ``box_id``'s ``kind`` into ``rect``."""

    kind: str
    box_id: str
    rect: Rect

    def __post_init__(self) -> None:
        if self.kind not in _PAINT_KINDS:
            raise ValueError(f"kind must be one of {_PAINT_KINDS}, got {self.kind!r}")


def build_display_list(root: Box, rects: Mapping[str, Rect]) -> list[PaintOp]:
    """Preorder display list: background, then text, then children."""
    raise NotImplementedError("TODO: implement build_display_list")


class RenderTree:
    """A ``Box`` tree with cached layout and dirty-subtree invalidation.

    TODO: index the tree by id (and parent) in ``__init__``, cache the
    rects from ``layout()``, track layout/paint dirty subtree roots in
    ``invalidate()``, and make ``relayout()`` recompute full geometry
    while reporting only the invalidated subtrees.
    """

    def __init__(self, root: Box) -> None:
        self.root = root
        self._layout_dirty: set[str] = set()
        self._paint_dirty: set[str] = set()
        self._viewport_width: int | None = None
        self._rects: dict[str, Rect] = {}

    def layout(self, viewport_width: int) -> dict[str, Rect]:
        """Full layout at ``viewport_width``; cached and clears dirty marks."""
        raise NotImplementedError("TODO: implement RenderTree.layout")

    def invalidate(self, box_id: str, kind: str) -> None:
        """Mark ``box_id``'s subtree dirty. ``kind`` in {layout, paint, style}."""
        raise NotImplementedError("TODO: implement RenderTree.invalidate")

    def is_dirty(self, box_id: str) -> bool:
        """``True`` if ``box_id`` is under any invalidated subtree root."""
        raise NotImplementedError("TODO: implement RenderTree.is_dirty")

    def relayout(self) -> set[str]:
        """Return ids whose layout was recomputed; clear all dirty marks."""
        raise NotImplementedError("TODO: implement RenderTree.relayout")


@dataclass(frozen=True)
class FrameEvent:
    """One profiler event in a frame: a style write, a geometry read, or paint."""

    kind: str
    timestamp_ms: float

    def __post_init__(self) -> None:
        if self.kind not in _EVENT_KINDS:
            raise ValueError(f"kind must be one of {_EVENT_KINDS}, got {self.kind!r}")


def detect_layout_thrashing(events: list[FrameEvent]) -> list[int]:
    """Indices of ``layout_read``\\ s that force a synchronous layout."""
    raise NotImplementedError("TODO: implement detect_layout_thrashing")


@dataclass(frozen=True)
class FrameReport:
    """Summary of one frame against the 16.6 ms budget."""

    duration_ms: float
    within_budget: bool
    thrash_indices: list[int]
    event_count: int


def analyze_frame(events: list[FrameEvent]) -> FrameReport:
    """Duration, budget check against FRAME_BUDGET_MS, and thrash indices."""
    raise NotImplementedError("TODO: implement analyze_frame")
