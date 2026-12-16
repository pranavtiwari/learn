"""Lesson 19-04: accessibility audit (starter).

Implement parse_hex_color, relative_luminance, contrast_ratio, passes_wcag_aa,
compute_tab_order, and audit_accessibility per README section 2. Dataclasses,
enums, and ARIA/tag tables are provided.
"""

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
    raise NotImplementedError("TODO: implement parse_hex_color")


def relative_luminance(color: Color | str) -> float:
    raise NotImplementedError("TODO: implement relative_luminance")


def contrast_ratio(fg: Color | str, bg: Color | str) -> float:
    raise NotImplementedError("TODO: implement contrast_ratio")


def passes_wcag_aa(ratio: float, *, large_text: bool = False) -> bool:
    raise NotImplementedError("TODO: implement passes_wcag_aa")


def compute_tab_order(root: Node) -> tuple[str, ...]:
    raise NotImplementedError("TODO: implement compute_tab_order")


def audit_accessibility(root: Node) -> AuditReport:
    raise NotImplementedError("TODO: implement audit_accessibility")
