# Hints for 19-04: Accessibility Audit: Contrast, Keyboard Navigation & ARIA

## Level 1 — Luminance Linearization and Color Inheritance

Convert 8-bit RGB channels (`0..255`) into `[0.0, 1.0]` floats before applying the
piecewise sRGB linearization threshold (`0.04045`). For `#RGB` shorthand strings
like `#abc`, expand each nibble (`#aabbcc`) before parsing base-16 integers.
During the recursive DOM walk, pass `(inherited_fg, inherited_bg)` down from
parent to child so child text nodes without explicit colors still get checked
against their ancestor's background.

## Level 2 — Document Order vs. Effective Tab Order

Collect focusable nodes in depth-first pre-order (`dom_order`), ignoring
`aria_hidden=True` or `tabindex < 0`. A node is focusable if `node.focusable`,
`node.tag in INTERACTIVE_TAGS`, or `node.tabindex is not None and node.tabindex >= 0`.
Then build `tab_order` by placing `tabindex > 0` nodes (sorted stably by
`tabindex`) ahead of `tabindex == 0` / `None` nodes. If `tab_order != dom_order`,
you know a positive `tabindex` broke natural reading order.

## Level 3 — Subtle Edge Cases in ARIA & Score Calculation

```python
large = node.font_size_px >= 24.0 or (node.bold and node.font_size_px >= 18.66)
ratio = contrast_ratio(eff_fg, eff_bg)
if not passes_wcag_aa(ratio, large_text=large):
    findings.append(Finding(node.node_id, "low-contrast", Severity.ERROR, ...))
```

Watch out for these corner cases:
1. Decorative images (`<img role="presentation">` or `role="none"`, or
   `aria_hidden=True`) intentionally have no `aria_label` and must **not** trigger
   `"missing-accessible-name"`.
2. Overlays can be marked via `is_overlay=True`, `tag == "dialog"`, or
   `role in {"dialog", "alertdialog"}` — check all three triggers.
3. `"redundant-aria-role"` uses `Severity.WARNING` (5-point deduction, does not
   fail `passed`), while all other rule violations use `Severity.ERROR` (15-point
   deduction, fails `passed`).
4. Ensure `contrast_ratio(a, b) == contrast_ratio(b, a)` by taking
   `(max(L1, L2) + 0.05) / (min(L1, L2) + 0.05)`.
