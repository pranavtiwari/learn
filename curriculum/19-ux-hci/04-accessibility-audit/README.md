# Lesson 19-04: Accessibility Audit: Contrast, Keyboard Navigation & ARIA

**Track:** `19-ux-hci` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 15-04

> Reference: self-contained DOM/style tree model. Define `Node`, `Color`, and
> audit helpers locally; do not import Track 15's HTML/CSS engine.

---

## 1. Why This Matters

Accessibility is structural engineering, not an afterthought checklist. When a
button is implemented as a clickable `<div>` with no keyboard focusability, a
modal trap omits `Escape` dismissal, status indicators rely solely on red vs.
green hues, or muted gray text drops below WCAG contrast ratios, entire classes
of users — keyboard-only engineers, screen-reader users, people with low vision
or color-vision deficiency, and anyone working in bright glare — are locked out.

Worse, well-intentioned teams often reach for ARIA attributes without knowing
the First Rule of ARIA: **never override native semantics with redundant or
invalid roles**. Static automated auditing over a DOM and computed-style tree
catches these failures before code ships, pinning each defect to the exact
offending node ID and a concrete remediation.

---

## 2. Core Mental Model

### 2.1 Tree Walk & Audit Pipeline

```text
  Node Tree (with inherited fg/bg colors, font metrics, ARIA, tabindex)
     |
     +--> [1] Contrast Ratio ------> relative_luminance(fg), contrast_ratio >= 4.5 / 3.0
     |
     +--> [2] Keyboard & Focus ----> tab_order, focus rings, positive tabindex, div-buttons
     |
     +--> [3] Overlays / Modals ---> dialog/overlay Escape dismissal + accessible name
     |
     +--> [4] ARIA & Semantics ----> valid roles, redundant native roles, labels, live regions
     |
     +--> [5] Non-Color Status ----> status indicators must carry text/icon beyond color
     |
     v
  AuditReport(findings, tab_order, score, passed)
```

### 2.2 WCAG 2.1 Relative Luminance & Contrast

Given an 8-bit sRGB `Color(r, g, b)` (or `#RGB` / `#RRGGBB` string via
`parse_hex_color`), linearize each channel `c = channel / 255.0`:

```text
c_lin = c / 12.92                      if c <= 0.04045
c_lin = ((c + 0.055) / 1.055) ** 2.4   otherwise
L     = 0.2126 * R_lin + 0.7152 * G_lin + 0.0722 * B_lin
ratio = (max(L1, L2) + 0.05) / (min(L1, L2) + 0.05)
```

Thresholds for `passes_wcag_aa(ratio, large_text=...)`:
- **Normal text:** `ratio >= 4.5`
- **Large text** (`font_size_px >= 24.0`, or `bold and font_size_px >= 18.66` —
  18pt regular or 14pt bold): `ratio >= 3.0`

During tree traversal, `fg_color` and `bg_color` inherit from the nearest
ancestor if omitted on a node (root defaults to `#000000` text on `#FFFFFF`
background). Any non-hidden node with non-empty `text.strip()` failing the AA
threshold emits `"low-contrast"`.

### 2.3 Keyboard Navigation, Overlays & ARIA Rules

- **Focusability & tab order:** Native interactive tags (`button`, `a`, `input`,
  `select`, `textarea`) and nodes with `tabindex >= 0` or `focusable=True` are
  focusable (unless `aria_hidden=True` or `tabindex < 0`). `compute_tab_order(root)`
  orders positive `tabindex > 0` nodes ascending (ties broken by document order)
  before `tabindex == 0` / natively focusable nodes in document order.
- **Interactive `<div>`/`<span>` widgets:** If a non-native node carries an
  interactive widget role (`button`, `link`, `menuitem`, `tab`, `checkbox`,
  `textbox`) without being focusable, emit `"unfocusable-interactive"`.
- **Focus rings & tabindex:** Any focusable node with `focus_ring_visible=False`
  emits `"missing-focus-ring"`. Any node with `tabindex > 0` emits
  `"positive-tabindex"`; if positive `tabindex` alters `tab_order` away from
  natural DOM document order, emit `"illogical-tab-order"` on the first displaced
  node.
- **Overlays & modals:** Any node with `is_overlay=True`, `tag == "dialog"`, or
  `role in {"dialog", "alertdialog"}` that has `escape_dismissible=False` emits
  `"overlay-missing-escape"`.
- **ARIA & accessible names:**
  - Unknown `role` not in `VALID_ARIA_ROLES` → `"invalid-aria-role"`.
  - Redundant explicit `role` matching the tag's implicit role (e.g.,
    `<button role="button">`, `<nav role="navigation">`, `<dialog role="dialog">`,
    `<main role="main">`, `<a role="link">`, `<img role="img">`, `<ul role="list">`,
    `<li role="listitem">`) → `"redundant-aria-role"` (`Severity.WARNING`).
  - Interactive element, overlay, or non-decorative `<img>` lacking both visible
    `text` and `aria_label` → `"missing-accessible-name"`.
  - Dynamic status region (`is_status_region=True`) lacking `aria_live` in
    `{"polite", "assertive"}` and `role` in `{"status", "alert"}` →
    `"missing-live-region"`.
  - Status indicator (`is_status_indicator=True`) with `has_non_color_cue=False` →
    `"color-only-status"`.

### 2.4 Failure Modes & Edge Cases

- **Invalid color strings or RGB bounds:** `Color(r, g, b)` rejects values outside
  `0..255` or booleans; `parse_hex_color` rejects non-hex characters or lengths
  other than 3 or 6 hex digits (after `#`) with `ValueError`.
- **Hidden subtrees:** Nodes with `aria_hidden=True` are excluded from
  `compute_tab_order` and text-contrast / accessible-name checks, though invalid
  positive `tabindex` on an `aria_hidden` node still should not enter tab order.
- **Scoring & pass semantics:** `Severity.ERROR` deducts 15 points and fails
  `passed`; `Severity.WARNING` (used for `"redundant-aria-role"`) deducts 5
  points without failing `passed` on its own. `score = max(0, 100 - 15 * errors - 5 * warnings)`.

### 2.5 Exact Starter API

- `Severity` (`ERROR = "error"`, `WARNING = "warning"`), `VALID_ARIA_ROLES`, `IMPLICIT_TAG_ROLES`, `INTERACTIVE_TAGS`, `INTERACTIVE_ROLES`
- `Color(r, g, b)` (frozen dataclass)
- `Node(node_id, tag, text="", role=None, aria_label=None, aria_live=None, aria_hidden=False, tabindex=None, focusable=False, focus_ring_visible=True, fg_color=None, bg_color=None, font_size_px=16.0, bold=False, is_overlay=False, escape_dismissible=False, is_status_region=False, is_status_indicator=False, has_non_color_cue=True, children=())` (frozen dataclass)
- `Finding(node_id, rule, severity, message, remediation)` (frozen dataclass)
- `AuditReport(findings, tab_order, score, passed)` (frozen dataclass)
- `parse_hex_color(value: str) -> Color`
- `relative_luminance(color: Color | str) -> float`
- `contrast_ratio(fg: Color | str, bg: Color | str) -> float`
- `passes_wcag_aa(ratio: float, *, large_text: bool = False) -> bool`
- `compute_tab_order(root: Node) -> tuple[str, ...]`
- `audit_accessibility(root: Node) -> AuditReport`

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 19-04
```

Open `work/19-04/a11y_audit.py` and implement WCAG 2.1 luminance/contrast
calculations, tab-order resolution, and the tree accessibility auditor per §2.
Run:

```bash
./learn test 19-04
./learn test 19-04 --solution
```

---

## 4. Further Reading

- W3C, *Web Content Accessibility Guidelines (WCAG) 2.1* — Success Criteria 1.4.1 (Use of Color), 1.4.3 (Contrast Minimum), 2.1.1 (Keyboard), 2.4.3 (Focus Order), 2.4.7 (Focus Visible), and 4.1.2 (Name, Role, Value).
- W3C, *WAI-ARIA Authoring Practices Guide (APG)* — Dialog (Modal) Pattern and "No ARIA is better than Bad ARIA."
- MDN Web Docs, "Understanding WCAG Contrast and Relative Luminance."
