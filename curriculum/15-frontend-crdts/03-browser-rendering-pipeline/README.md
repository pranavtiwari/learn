# Lesson 15-03: Browser Rendering Pipeline: Layout, Paint & Frame-Budget Profiling

**Track:** `15-frontend-crdts` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 15-02

---

## 1. Why This Matters

Every frame a browser draws runs the same pipeline: build the DOM, resolve styles, lay out boxes, paint pixels, composite layers. Understanding where time goes in that pipeline is the difference between a page that holds 60 fps and one that janks — long tasks, forced reflows, and paint storms are the classic causes. This lesson builds a simplified, deterministic model of the pipeline in Python:

- a **box-model layout engine** (block stacking + flex rows) with exact margin/padding arithmetic,
- a **paint display-list builder** (preorder background/text ops),
- **dirty-subtree invalidation** (`RenderTree`) modelling how browsers avoid redoing work — paint-only changes skip layout entirely,
- a **frame profiler** that detects layout thrashing (interleaved style writes and geometry reads forcing synchronous layouts) against the 16.6 ms frame budget.

The model is deliberately simplified (uniform padding/margin values, integer geometry, no inline layout), but the invariants — padding-box geometry, outer sizes, invalidation granularity, write/read batching — are the real ones.

---

## 2. Core Mental Model

### 2.1 The rendering pipeline

```text
DOM ──► Style ──► Layout ──► Paint ──► Composite
(tree)  (resolve  (geometry: (display   (layers →
         '',     x/y/w/h per  list:      screen)
         cascade) box)        bg/text)
           ▲          ▲
     style change   geometry-affecting change
     triggers       triggers reflow (layout);
     style recalc   paint-only change (color,
                    text) triggers repaint only
```

- **Reflow (layout)** recomputes box geometry for the (sub)tree. Triggered by changes to width/height/padding/margin/display, added/removed boxes, or a viewport resize.
- **Repaint (paint)** only re-records display-list operations — no geometry changes. Triggered by color/background/text changes.
- A **style** change that can affect geometry must redo layout *and* paint; a paint-only change must not pay for layout. Getting this distinction right is the core optimisation this lesson models.

### 2.2 Box-model arithmetic (uniform values)

`Style(width, height, padding, margin, display)` uses **one** padding and **one** margin for all sides; `width`/`height` are **content-box** sizes (`None` = auto). The emitted `Rect` is the **padding box**: `width = content + 2*padding`, and `x, y` is its top-left *after* the margin offset (`x = origin_x + margin`). The space a box consumes in its parent is its **outer** size: `rect.width + 2*margin`.

- Auto content width = `available_width - 2*margin - 2*padding`, clamped at 0, where `available_width` is the parent's content width. An explicit `width` overrides this.
- **Block** containers stack children vertically with a cursor; auto content height = sum of children's outer heights (0 for a leaf — `text` never affects geometry here).
- **Flex** containers (`display="flex"`) place children left-to-right on one row. Flex children **must** have an explicit width; without one they get content width 0. Row auto height = max child outer height.
- An explicit `height` fixes content height regardless of children (children still lay out and may overflow).
- Children lay out inside the parent's **content area** (origin = padding-box origin + padding, width = parent content width).

### 2.3 Dirty-subtree invalidation

Real engines mark the smallest dirty subtree and redo only that. `RenderTree.invalidate(box_id, kind)` stores the dirty root: `"paint"` ⇒ paint-only; `"layout"` and `"style"` (style = layout + paint) ⇒ layout-dirty. `relayout()` returns the union of subtrees under layout-dirty roots (`set()` for paint-only), recomputes full geometry, and clears all marks. The reported set is the contract; the full recompute is the documented simplification (a shifted following sibling is *not* in the reported set).

### 2.4 Forced synchronous layout & thrashing; the frame budget

Reading geometry (e.g. `offsetWidth`) after writing styles forces the browser to run layout *synchronously, right now* — a **forced synchronous layout**. JS that alternates write→read→write→read pays a full layout per read: **layout thrashing**. Batching all writes, then all reads, pays once. The profiler rule here: a `layout_read` is thrashing if the most recent prior event among {`style_write`, `layout_read`} is a write (the first read after ≥1 writes); `paint` events neither trigger nor reset this.

At 60 fps a frame gets **16.6 ms** (`FRAME_BUDGET_MS`) for style + layout + paint + composite; `analyze_frame` reports duration (last − first timestamp) and whether it fits the budget.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 15-03
```

Open `work/15-03/renderpipe.py` and implement (stdlib only, `from __future__ import annotations`, data-model classes and their validation are given):

1. **`Style` / `Box` / `Rect`** (given): `Style` validates `display ∈ {"block", "flex"}` and non-negative `width`/`height`/`padding`/`margin` (`ValueError`); `Box` requires a non-empty `id` (`ValueError`).
2. **`layout_box(box, available_width, origin_x=0, origin_y=0) -> dict[str, Rect]`** — recursive layout per §2.2: own content width (explicit or auto-clamped), padding-box origin `origin + margin`, children inside the content area; block vertical stacking vs. flex row (no-width flex child ⇒ content width 0); explicit `height` overrides auto height; leaf auto height 0.
3. **`build_display_list(root, rects) -> list[PaintOp]`** — preorder: every box emits `"background"`, then `"text"` iff `text is not None`, then children. `PaintOp(kind, box_id, rect)` validates kind ∈ `{"background", "text"}`.
4. **`RenderTree`** — `__init__(root)` indexes ids/parents; `layout(viewport_width)` full layout, cached, clears dirty marks; `invalidate(box_id, kind)` with `kind ∈ {"layout", "paint", "style"}` (`ValueError` on bad kind, `KeyError` on unknown id); `is_dirty(box_id)` true iff `box_id` is under any dirty subtree root (`KeyError` on unknown id); `relayout()` returns the union of layout-invalidated subtrees (`set()` for paint-only), recomputes full geometry at the last viewport width when layout is dirty, and clears all marks.
5. **Frame profiler** — `FrameEvent(kind, timestamp_ms)` validates `kind ∈ {"style_write", "layout_read", "paint"}`. `detect_layout_thrashing(events) -> list[int]` per §2.4. `analyze_frame(events) -> FrameReport(duration_ms, within_budget, thrash_indices, event_count)` with duration 0 for <2 events and `within_budget = duration <= FRAME_BUDGET_MS` (16.6).

Run the test suite:

```bash
./learn test 15-03
```

---

## 4. Further Reading

- web.dev, *"The Critical Rendering Path"* and *"Rendering performance"* — the pipeline stages, forced synchronous layouts, and the 16.6 ms budget in production terms.
- MDN Web Docs, *"How browsers render pages"* and the CSS box model / flex layout references — the real (non-uniform) geometry this lesson simplifies.
- Google Chrome Developers, *"Layout thrashing"* guidance in web.dev performance articles — write-then-read batching patterns for avoiding forced reflows.
