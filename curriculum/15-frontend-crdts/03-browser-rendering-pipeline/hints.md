# Hints for 15-03: Browser Rendering Pipeline

## Level 1 — Box Arithmetic Before Recursion

Every rect is a **padding box**: width = content width + `2*padding`,
positioned after the margin offset (`x = origin_x + margin`). Decide
three numbers for the current box first — content width, padding-box
origin, content origin (`x + padding`) — and only then recurse:

- content width: `style.width` if set, else
  `max(0, available_width - 2*margin - 2*padding)`, where
  `available_width` is the *parent's* content width.
- explicit `style.height` overrides the auto height completely;
  children are still laid out (they may overflow).

`text` never affects geometry, and a leaf with no explicit height
has content height 0.

## Level 2 — Block Cursor vs. Flex Row, and Preorder Paint

Block containers keep a vertical cursor starting at the content
origin: lay each child out at `(content_x, cursor_y)` with
`available_width = content_width`, then advance the cursor by the
child's *outer* height (`rect.height + 2*margin`). Auto height is
the sum of outer heights.

Flex containers keep a horizontal cursor instead: lay each child at
`(cursor_x, content_y)` and advance by outer width. Flex children
**must** have an explicit width — without one, pass an available
width of `2*margin + 2*padding` so the child's auto-width arithmetic
yields content width 0. Row auto height is the *max* outer height.

For paint, walk preorder and emit per node: `background`, then
`text` (only if `text is not None`), then recurse into children.

## Level 3 — Dirty Subtrees and the Pending-Write Flag

For `RenderTree`, index `id -> Box` and `id -> parent_id` once in
`__init__`. `invalidate` stores only the *root* id of each dirty
subtree (`"paint"` → paint set; `"layout"`/`"style"` → layout set).
`is_dirty` walks parent pointers up to check whether any ancestor is
a dirty root. `relayout()` unions the subtree ids under every
layout-dirty root, recomputes the *full* layout at the cached
viewport width (fresh geometry may shift following siblings — that
is expected and documented), and clears both sets; paint-only dirty
returns `set()` with geometry untouched.

For thrashing, one boolean is the whole algorithm:

```python
pending_write = False
for i, ev in enumerate(events):
    if ev.kind == "style_write":
        pending_write = True
    elif ev.kind == "layout_read":
        if pending_write:
            thrashing.append(i)
        pending_write = False
    # "paint": do nothing -- it neither triggers nor resets
```

The first read after one-or-more writes forces a synchronous layout;
subsequent reads are clean until the next write.
