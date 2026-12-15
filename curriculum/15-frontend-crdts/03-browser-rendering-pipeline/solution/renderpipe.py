"""Lesson 15-03: Browser Rendering Pipeline -- layout, paint, frame budget.

A simplified, deterministic model of the browser pipeline

    DOM -> Style -> Layout -> Paint -> Composite

with a uniform (single-value) CSS box model: every box has one
``padding`` and one ``margin`` applied to all four sides, and
``width``/``height`` in :class:`Style` are *content-box* sizes.

Geometry conventions (the contract the tests pin down):

* A :class:`Rect` describes the **padding box** (content + padding).
  Its ``x``/``y`` is the top-left of the padding box, i.e. already
  offset by the box's own margin from its placement origin.
* ``outer_width  = width  + 2 * margin`` (likewise for height): the
  space a box consumes in its parent's flow.
* Auto content width = ``available_width - 2*margin - 2*padding``,
  clamped at 0, where ``available_width`` is the parent's content
  width.  An explicit ``style.width`` overrides this.
* Block containers stack children vertically; a block container's
  auto content height is the sum of its children's outer heights.
* Flex containers (``display="flex"``) lay children left-to-right on
  one row; every flex child **must** have an explicit ``width`` --
  a flex child without one gets content width 0.  The row's auto
  content height is the maximum child outer height.
* An explicit ``style.height`` fixes the content height regardless
  of children (children are still laid out and may overflow).
* A leaf with no explicit height has content height 0; ``text``
  never affects geometry in this model.

Invalidation is a deliberate simplification: :meth:`RenderTree.relayout`
recomputes the *full* layout when anything layout-related is dirty,
but **reports** only the union of the subtrees rooted at the
layout-invalidated boxes.  Geometry after an invalidated box can
shift following siblings in the returned rects even though those
siblings are not in the reported affected set -- a real engine
tracks that propagation precisely; here the reported set is the
specification, the recomputation is exact.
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

    ``available_width`` is the parent's content width (the space this
    box's margin box may occupy horizontally).  ``origin_x``/``origin_y``
    is where the parent places this box's margin box; the returned
    rect for ``box`` is its padding box, offset by its own margin.
    """
    style = box.style
    if style.width is not None:
        content_width = style.width
    else:
        content_width = max(0, available_width - 2 * style.margin - 2 * style.padding)

    x = origin_x + style.margin
    y = origin_y + style.margin
    content_x = x + style.padding
    content_y = y + style.padding

    rects: dict[str, Rect] = {}
    if style.display == "flex":
        cursor_x = content_x
        auto_height = 0
        for child in box.children:
            if child.style.width is None:
                # Flex children without an explicit width get content
                # width 0: shrink the available width so the child's
                # own auto-width arithmetic yields exactly 0.
                child_available = 2 * child.style.margin + 2 * child.style.padding
            else:
                child_available = content_width
            child_rects = layout_box(child, child_available, cursor_x, content_y)
            rects.update(child_rects)
            child_rect = child_rects[child.id]
            outer_w = child_rect.width + 2 * child.style.margin
            outer_h = child_rect.height + 2 * child.style.margin
            cursor_x += outer_w
            auto_height = max(auto_height, outer_h)
    else:  # block
        cursor_y = content_y
        auto_height = 0
        for child in box.children:
            child_rects = layout_box(child, content_width, content_x, cursor_y)
            rects.update(child_rects)
            child_rect = child_rects[child.id]
            outer_h = child_rect.height + 2 * child.style.margin
            cursor_y += outer_h
            auto_height += outer_h

    content_height = style.height if style.height is not None else auto_height
    rects[box.id] = Rect(
        x=x,
        y=y,
        width=content_width + 2 * style.padding,
        height=content_height + 2 * style.padding,
    )
    return rects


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
    """Preorder display list: background, then text, then children.

    Every box emits a ``"background"`` op; a box whose ``text`` is not
    ``None`` emits a ``"text"`` op immediately after its background
    and before its children.  Raises ``KeyError`` if a box id is
    missing from ``rects``.
    """
    ops: list[PaintOp] = []

    def walk(box: Box) -> None:
        rect = rects[box.id]
        ops.append(PaintOp("background", box.id, rect))
        if box.text is not None:
            ops.append(PaintOp("text", box.id, rect))
        for child in box.children:
            walk(child)

    walk(root)
    return ops


class RenderTree:
    """A ``Box`` tree with cached layout and dirty-subtree invalidation.

    ``invalidate(box_id, "paint")`` marks only that subtree paint-dirty;
    ``"layout"`` and ``"style"`` (style == layout + paint) mark it
    layout-dirty.  :meth:`relayout` returns the union of the subtrees
    rooted at layout-invalidated boxes (``set()`` for paint-only or
    no invalidations), recomputes the full layout geometry when any
    layout invalidation is pending, and clears every dirty mark.
    """

    def __init__(self, root: Box) -> None:
        self.root = root
        self._by_id: dict[str, Box] = {}
        self._parent: dict[str, str | None] = {}

        def index(box: Box, parent_id: str | None) -> None:
            self._by_id[box.id] = box
            self._parent[box.id] = parent_id
            for child in box.children:
                index(child, box.id)

        index(root, None)
        self._layout_dirty: set[str] = set()  # roots of dirty subtrees
        self._paint_dirty: set[str] = set()
        self._viewport_width: int | None = None
        self._rects: dict[str, Rect] = {}

    # -- internal helpers -------------------------------------------------

    def _subtree_ids(self, box_id: str) -> set[str]:
        ids: set[str] = set()

        def walk(box: Box) -> None:
            ids.add(box.id)
            for child in box.children:
                walk(child)

        walk(self._by_id[box_id])
        return ids

    def _is_under_any(self, box_id: str, roots: set[str]) -> bool:
        current: str | None = box_id
        while current is not None:
            if current in roots:
                return True
            current = self._parent.get(current)
        return False

    # -- public API -------------------------------------------------------

    def layout(self, viewport_width: int) -> dict[str, Rect]:
        """Full layout at ``viewport_width``; cached and clears dirty marks."""
        self._viewport_width = viewport_width
        self._rects = layout_box(self.root, viewport_width, 0, 0)
        self._layout_dirty.clear()
        self._paint_dirty.clear()
        return dict(self._rects)

    def invalidate(self, box_id: str, kind: str) -> None:
        """Mark ``box_id``'s subtree dirty according to ``kind``.

        ``kind`` must be ``"layout"``, ``"paint"`` or ``"style"``
        (``"style"`` behaves exactly like ``"layout"``: the subtree
        needs re-layout and re-paint).  ``ValueError`` on a bad kind,
        ``KeyError`` on an unknown ``box_id``.
        """
        if kind not in _INVALIDATION_KINDS:
            raise ValueError(f"kind must be one of {_INVALIDATION_KINDS}, got {kind!r}")
        if box_id not in self._by_id:
            raise KeyError(box_id)
        if kind == "paint":
            self._paint_dirty.add(box_id)
        else:  # "layout" or "style"
            self._layout_dirty.add(box_id)

    def is_dirty(self, box_id: str) -> bool:
        """``True`` if ``box_id`` is under any invalidated subtree root.

        Raises ``KeyError`` for an unknown ``box_id``.
        """
        if box_id not in self._by_id:
            raise KeyError(box_id)
        return self._is_under_any(box_id, self._layout_dirty) or self._is_under_any(
            box_id, self._paint_dirty
        )

    def relayout(self) -> set[str]:
        """Recompute layout if needed; return ids whose layout was redone.

        Paint-only (or no) invalidations return ``set()`` and clear the
        paint marks without touching geometry.  Layout/style
        invalidations return the union of the invalidated subtrees and
        recompute the full geometry at the last ``layout()`` viewport
        width (0 if ``layout()`` was never called).  All marks are
        cleared either way.
        """
        affected: set[str] = set()
        for root_id in self._layout_dirty:
            affected |= self._subtree_ids(root_id)
        if self._layout_dirty:
            viewport = self._viewport_width if self._viewport_width is not None else 0
            self._rects = layout_box(self.root, viewport, 0, 0)
        self._layout_dirty.clear()
        self._paint_dirty.clear()
        return affected


@dataclass(frozen=True)
class FrameEvent:
    """One profiler event in a frame: a style write, a geometry read, or paint."""

    kind: str
    timestamp_ms: float

    def __post_init__(self) -> None:
        if self.kind not in _EVENT_KINDS:
            raise ValueError(f"kind must be one of {_EVENT_KINDS}, got {self.kind!r}")


def detect_layout_thrashing(events: list[FrameEvent]) -> list[int]:
    """Indices of ``layout_read``\\ s that force a synchronous layout.

    A read is a forced synchronous layout when, among prior events,
    the most recent of {``style_write``, ``layout_read``} is a
    ``style_write`` -- i.e. it is the *first* read after one or more
    writes.  ``paint`` events neither trigger nor reset this.
    Batched reads-then-writes therefore produce no thrashing, while
    the classic write/read/write/read loop flags every read.
    """
    thrashing: list[int] = []
    pending_write = False
    for i, event in enumerate(events):
        if event.kind == "style_write":
            pending_write = True
        elif event.kind == "layout_read":
            if pending_write:
                thrashing.append(i)
            pending_write = False
        # "paint" events leave the pending-write state untouched.
    return thrashing


@dataclass(frozen=True)
class FrameReport:
    """Summary of one frame against the 16.6 ms budget."""

    duration_ms: float
    within_budget: bool
    thrash_indices: list[int]
    event_count: int


def analyze_frame(events: list[FrameEvent]) -> FrameReport:
    """Duration (last - first timestamp, 0 if fewer than 2 events),
    budget check against :data:`FRAME_BUDGET_MS`, and thrash indices."""
    if len(events) >= 2:
        duration = float(events[-1].timestamp_ms - events[0].timestamp_ms)
    else:
        duration = 0.0
    return FrameReport(
        duration_ms=duration,
        within_budget=duration <= FRAME_BUDGET_MS,
        thrash_indices=detect_layout_thrashing(events),
        event_count=len(events),
    )
