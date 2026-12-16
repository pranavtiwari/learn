"""Lesson 19-04: accessibility audit (solution)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"


INTERACTIVE_TAGS: frozenset[str] = frozenset(
    {"button", "a", "input", "select", "textarea"}
)

INTERACTIVE_ROLES: frozenset[str] = frozenset(
    {"button", "link", "menuitem", "tab", "checkbox", "textbox"}
)

IMPLICIT_TAG_ROLES: dict[str, str] = {
    "button": "button",
    "a": "link",
    "nav": "navigation",
    "main": "main",
    "header": "banner",
    "footer": "contentinfo",
    "dialog": "dialog",
    "img": "img",
    "ul": "list",
    "ol": "list",
    "li": "listitem",
}

VALID_ARIA_ROLES: frozenset[str] = frozenset(
    {
        "alert",
        "alertdialog",
        "application",
        "article",
        "banner",
        "button",
        "checkbox",
        "complementary",
        "contentinfo",
        "dialog",
        "document",
        "form",
        "grid",
        "heading",
        "img",
        "link",
        "list",
        "listbox",
        "listitem",
        "main",
        "menu",
        "menubar",
        "menuitem",
        "navigation",
        "none",
        "option",
        "presentation",
        "progressbar",
        "radio",
        "region",
        "search",
        "separator",
        "slider",
        "spinbutton",
        "status",
        "switch",
        "tab",
        "tablist",
        "tabpanel",
        "textbox",
        "toolbar",
        "tooltip",
        "tree",
        "treeitem",
    }
)


def _validate_channel(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 255:
        raise ValueError(f"{name} must be an integer in 0..255, got {value!r}")
    return value


@dataclass(frozen=True)
class Color:
    r: int
    g: int
    b: int

    def __post_init__(self) -> None:
        _validate_channel(self.r, "r")
        _validate_channel(self.g, "g")
        _validate_channel(self.b, "b")


@dataclass(frozen=True)
class Node:
    node_id: str
    tag: str
    text: str = ""
    role: str | None = None
    aria_label: str | None = None
    aria_live: str | None = None
    aria_hidden: bool = False
    tabindex: int | None = None
    focusable: bool = False
    focus_ring_visible: bool = True
    fg_color: str | None = None
    bg_color: str | None = None
    font_size_px: float = 16.0
    bold: bool = False
    is_overlay: bool = False
    escape_dismissible: bool = False
    is_status_region: bool = False
    is_status_indicator: bool = False
    has_non_color_cue: bool = True
    children: tuple[Node, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.node_id, str) or not self.node_id.strip():
            raise ValueError("node_id must be a non-empty string")
        if not isinstance(self.tag, str) or not self.tag.strip():
            raise ValueError("tag must be a non-empty string")
        object.__setattr__(self, "tag", self.tag.strip().lower())
        if not math.isfinite(self.font_size_px) or self.font_size_px <= 0:
            raise ValueError("font_size_px must be finite and > 0")
        object.__setattr__(self, "children", tuple(self.children))


@dataclass(frozen=True)
class Finding:
    node_id: str
    rule: str
    severity: Severity
    message: str
    remediation: str


@dataclass(frozen=True)
class AuditReport:
    findings: tuple[Finding, ...]
    tab_order: tuple[str, ...]
    score: int
    passed: bool


def parse_hex_color(value: str) -> Color:
    if not isinstance(value, str):
        raise ValueError(f"hex color must be a string, got {value!r}")
    s = value.strip()
    if s.startswith("#"):
        s = s[1:]
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError(f"invalid hex color {value!r}")
    try:
        r = int(s[0:2], 16)
        g = int(s[2:4], 16)
        b = int(s[4:6], 16)
    except ValueError as exc:
        raise ValueError(f"invalid hex color {value!r}") from exc
    return Color(r=r, g=g, b=b)


def _as_color(color: Color | str) -> Color:
    return color if isinstance(color, Color) else parse_hex_color(color)


def _linearize_channel(channel: int) -> float:
    c = channel / 255.0
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(color: Color | str) -> float:
    col = _as_color(color)
    r = _linearize_channel(col.r)
    g = _linearize_channel(col.g)
    b = _linearize_channel(col.b)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: Color | str, bg: Color | str) -> float:
    l1 = relative_luminance(fg)
    l2 = relative_luminance(bg)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def passes_wcag_aa(ratio: float, *, large_text: bool = False) -> bool:
    if not math.isfinite(ratio) or ratio < 1.0:
        raise ValueError(f"contrast ratio must be finite and >= 1.0, got {ratio!r}")
    threshold = 3.0 if large_text else 4.5
    return ratio >= threshold


def _is_focusable(node: Node) -> bool:
    if node.aria_hidden:
        return False
    if node.tabindex is not None and node.tabindex < 0:
        return False
    return (
        node.focusable
        or node.tag in INTERACTIVE_TAGS
        or (node.tabindex is not None and node.tabindex >= 0)
    )


def _collect_focusable_nodes(root: Node) -> list[Node]:
    out: list[Node] = []

    def walk(node: Node) -> None:
        if _is_focusable(node):
            out.append(node)
        for child in node.children:
            walk(child)

    walk(root)
    return out


def compute_tab_order(root: Node) -> tuple[str, ...]:
    focusable = _collect_focusable_nodes(root)
    positive: list[tuple[int, int, str]] = []
    natural: list[str] = []
    for idx, node in enumerate(focusable):
        if node.tabindex is not None and node.tabindex > 0:
            positive.append((node.tabindex, idx, node.node_id))
        else:
            natural.append(node.node_id)
    positive.sort(key=lambda item: (item[0], item[1]))
    return tuple(item[2] for item in positive) + tuple(natural)


def _has_accessible_name(node: Node) -> bool:
    return bool((node.aria_label or "").strip() or node.text.strip())


def audit_accessibility(root: Node) -> AuditReport:
    findings: list[Finding] = []
    focusable_nodes = _collect_focusable_nodes(root)
    dom_order = tuple(n.node_id for n in focusable_nodes)
    tab_order = compute_tab_order(root)

    if tab_order != dom_order:
        for t_id, d_id in zip(tab_order, dom_order):
            if t_id != d_id:
                findings.append(
                    Finding(
                        node_id=t_id,
                        rule="illogical-tab-order",
                        severity=Severity.ERROR,
                        message=(
                            f"Focus order diverges from DOM order at {t_id!r} "
                            f"(expected {d_id!r})."
                        ),
                        remediation="Use tabindex='0' and align visual/DOM order instead of positive tabindex.",
                    )
                )
                break

    def walk(node: Node, inherited_fg: str, inherited_bg: str) -> None:
        eff_fg = node.fg_color if node.fg_color is not None else inherited_fg
        eff_bg = node.bg_color if node.bg_color is not None else inherited_bg

        # 1. Contrast ratio on visible text
        if not node.aria_hidden and node.text.strip():
            ratio = contrast_ratio(eff_fg, eff_bg)
            large = node.font_size_px >= 24.0 or (
                node.bold and node.font_size_px >= 18.66
            )
            if not passes_wcag_aa(ratio, large_text=large):
                required = 3.0 if large else 4.5
                findings.append(
                    Finding(
                        node_id=node.node_id,
                        rule="low-contrast",
                        severity=Severity.ERROR,
                        message=(
                            f"Contrast ratio {ratio:.2f}:1 ({eff_fg} on {eff_bg}) "
                            f"is below WCAG AA {required:.1f}:1."
                        ),
                        remediation=f"Darken foreground or adjust background so contrast >= {required:.1f}:1.",
                    )
                )

        # 2. Keyboard operability & focus rings
        if node.tabindex is not None and node.tabindex > 0:
            findings.append(
                Finding(
                    node_id=node.node_id,
                    rule="positive-tabindex",
                    severity=Severity.ERROR,
                    message=f"Positive tabindex={node.tabindex} overrides natural keyboard order.",
                    remediation="Replace positive tabindex with 0 (or native interactive element) in DOM order.",
                )
            )

        if _is_focusable(node) and not node.focus_ring_visible:
            findings.append(
                Finding(
                    node_id=node.node_id,
                    rule="missing-focus-ring",
                    severity=Severity.ERROR,
                    message="Focusable control suppresses visible focus indicator.",
                    remediation="Provide a visible :focus-visible outline or ring.",
                )
            )

        if (
            not node.aria_hidden
            and node.role in INTERACTIVE_ROLES
            and node.tag not in INTERACTIVE_TAGS
            and not node.focusable
            and (node.tabindex is None or node.tabindex < 0)
        ):
            findings.append(
                Finding(
                    node_id=node.node_id,
                    rule="unfocusable-interactive",
                    severity=Severity.ERROR,
                    message=f"<{node.tag} role={node.role!r}> is not keyboard focusable.",
                    remediation="Use a native <button>/<a> element or add tabindex='0' with keyboard handlers.",
                )
            )

        # 3. Overlay / modal Escape dismissal
        is_overlay = (
            node.is_overlay
            or node.tag == "dialog"
            or node.role in {"dialog", "alertdialog"}
        )
        if is_overlay and not node.escape_dismissible:
            findings.append(
                Finding(
                    node_id=node.node_id,
                    rule="overlay-missing-escape",
                    severity=Severity.ERROR,
                    message="Overlay/modal dialog cannot be dismissed with the Escape key.",
                    remediation="Bind Escape keydown to close the overlay and restore focus to the trigger.",
                )
            )

        # 4. ARIA role validity, redundancy, accessible names & live regions
        if node.role is not None:
            if node.role not in VALID_ARIA_ROLES:
                findings.append(
                    Finding(
                        node_id=node.node_id,
                        rule="invalid-aria-role",
                        severity=Severity.ERROR,
                        message=f"Unknown ARIA role {node.role!r}.",
                        remediation="Use a valid WAI-ARIA role or omit role to rely on native semantics.",
                    )
                )
            elif IMPLICIT_TAG_ROLES.get(node.tag) == node.role:
                findings.append(
                    Finding(
                        node_id=node.node_id,
                        rule="redundant-aria-role",
                        severity=Severity.WARNING,
                        message=f"Redundant role={node.role!r} on <{node.tag}>.",
                        remediation=f"Remove role={node.role!r}; <{node.tag}> already carries this implicit role.",
                    )
                )

        if not node.aria_hidden:
            needs_name = (
                node.tag in INTERACTIVE_TAGS
                or node.role in INTERACTIVE_ROLES
                or is_overlay
                or (
                    node.tag == "img"
                    and node.role not in {"presentation", "none"}
                )
            )
            if needs_name and not _has_accessible_name(node):
                findings.append(
                    Finding(
                        node_id=node.node_id,
                        rule="missing-accessible-name",
                        severity=Severity.ERROR,
                        message=f"<{node.tag}> lacks text content or aria_label.",
                        remediation="Add visible text, aria-label, or alt text (or role='presentation' for decorative images).",
                    )
                )

        if (
            node.is_status_region
            and (node.aria_live or "off") not in {"polite", "assertive"}
            and node.role not in {"status", "alert"}
        ):
            findings.append(
                Finding(
                    node_id=node.node_id,
                    rule="missing-live-region",
                    severity=Severity.ERROR,
                    message="Dynamic status region lacks aria-live announcement.",
                    remediation="Set aria_live='polite' (or role='status'/'alert') on the status container.",
                )
            )

        # 5. Color-independence of status cues
        if node.is_status_indicator and not node.has_non_color_cue:
            findings.append(
                Finding(
                    node_id=node.node_id,
                    rule="color-only-status",
                    severity=Severity.ERROR,
                    message="Status indicator conveys meaning by color alone.",
                    remediation="Pair color with a text label, icon, or pattern.",
                )
            )

        for child in node.children:
            walk(child, eff_fg, eff_bg)

    walk(root, "#000000", "#FFFFFF")
    errors = sum(1 for f in findings if f.severity == Severity.ERROR)
    warnings = sum(1 for f in findings if f.severity == Severity.WARNING)
    score = max(0, 100 - 15 * errors - 5 * warnings)
    return AuditReport(
        findings=tuple(findings),
        tab_order=tab_order,
        score=score,
        passed=errors == 0,
    )
