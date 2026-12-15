"""Lesson 15-04: HTML/CSS parser, DOM tree & selector matching engine (starter).

Implement everything in this module using only the Python standard
library.  Do NOT use stdlib HTML/XML parsers for HTML
parsing — write the tokenizer yourself (``re`` is allowed).
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = [
    "CSSParseError",
    "HTMLParseError",
    "VOID_ELEMENTS",
    "Compound",
    "Node",
    "Rule",
    "Selector",
    "computed_style",
    "matches",
    "parse_css",
    "parse_html",
    "parse_selector",
    "query_selector_all",
    "specificity",
]

VOID_ELEMENTS = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "source", "track", "wbr",
    }
)


class HTMLParseError(ValueError):
    """Raised for malformed HTML input."""


class CSSParseError(ValueError):
    """Raised for malformed CSS input (e.g. unbalanced braces)."""


@dataclass
class Node:
    """A DOM node: an element, a ``#text`` node, or the ``#document`` root.

    ``parent`` is set when the node is appended to a parent (by the
    parser) and is excluded from ``repr``/equality to avoid cycles.
    """

    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list["Node"] = field(default_factory=list)
    text: str = ""
    parent: "Node | None" = field(default=None, repr=False, compare=False)

    @property
    def element_children(self) -> list["Node"]:
        """Direct children that are elements (not ``#text``/``#document``)."""
        raise NotImplementedError("TODO: implement element_children")

    def text_content(self) -> str:
        """Recursive joined text of this subtree (in document order)."""
        raise NotImplementedError("TODO: implement text_content")

    def get_attribute(self, name: str, default: str | None = None) -> str | None:
        """Return attribute ``name`` or ``default`` when absent."""
        raise NotImplementedError("TODO: implement get_attribute")


@dataclass(frozen=True)
class Rule:
    selectors: tuple[str, ...]
    declarations: dict[str, str]
    order: int


@dataclass(frozen=True)
class Compound:
    """One compound selector (no combinator), e.g. ``div.x#y[a=b]``."""

    tag: str | None = None  # None, "*", or a lowercase tag name
    id: str | None = None
    classes: tuple[str, ...] = ()
    attrs: tuple[tuple[str, str | None], ...] = ()


@dataclass
class Selector:
    """A parsed complex selector.

    ``parts`` is a left-to-right list of ``(combinator_to_left, compound)``
    pairs: the leftmost combinator is ``None``; later ones are ``" "``
    (descendant) or ``">"`` (child).
    """

    parts: list[tuple[str | None, Compound]]


def parse_html(src: str) -> Node:
    """Parse ``src`` into a DOM tree rooted at a ``#document`` node.

    Handle open tags, all attribute quoting forms (double, single,
    unquoted, boolean -> ``""``), self-closing tags, void elements,
    ``<!-- -->`` comments and ``<!DOCTYPE...>`` (skipped), mismatched
    closing tags (pop until the match, auto-closing intermediates;
    unmatched closers ignored), EOF auto-close, and ``#text`` children
    for segments containing non-whitespace (raw segment stored).
    """
    raise NotImplementedError("TODO: implement parse_html")


def parse_css(src: str) -> list[Rule]:
    """Parse rulesets ``sel1, sel2 { prop: value; ... }`` into ``Rule``s.

    Strip ``/* */`` comments; split declarations on ``;`` then the first
    ``:``; skip chunks without ``:``; unbalanced braces raise
    :class:`CSSParseError`.  ``Rule.order`` is 0-based source order.
    """
    raise NotImplementedError("TODO: implement parse_css")


def parse_selector(selector: str) -> Selector:
    """Parse a complex selector.

    Support compounds (tag/``*``, ``.class``, ``#id``, ``[attr]``,
    ``[attr=value]``) joined by descendant (whitespace) and child
    (``>``) combinators.  ``:`` (pseudo-classes) and empty/invalid
    selectors raise ``ValueError``.
    """
    raise NotImplementedError("TODO: implement parse_selector")


def specificity(selector: str | Selector) -> tuple[int, int, int]:
    """Return ``(ids, classes+attrs, tags)``; ``*`` counts 0."""
    raise NotImplementedError("TODO: implement specificity")


def matches(node: Node, selector: str | Selector) -> bool:
    """Whether element ``node`` matches ``selector``, right-to-left.

    ``#text`` (and ``#document``) nodes never match.
    """
    raise NotImplementedError("TODO: implement matches")


def query_selector_all(root: Node, selector: str | Selector) -> list[Node]:
    """All elements in ``root``'s subtree matching ``selector``, in
    document (pre-order) order; elements only."""
    raise NotImplementedError("TODO: implement query_selector_all")


def computed_style(node: Node, rules: list[Rule]) -> dict[str, str]:
    """Resolve the cascade for ``node``.

    Matching rules apply in ascending ``(best_matching_specificity,
    rule.order)`` order; the inline ``style`` attribute overrides all.
    """
    raise NotImplementedError("TODO: implement computed_style")
