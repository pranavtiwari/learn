"""Lesson 15-04: HTML/CSS parser, DOM tree & selector matching engine.

Stdlib only.  HTML is tokenised by hand;
``re`` is used only for small CSS comment / attribute-value helpers.
"""

from __future__ import annotations

import re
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


def _append(parent: "Node", child: "Node") -> "Node":
    child.parent = parent
    parent.children.append(child)
    return child


@dataclass
class Node:
    """A DOM node: an element, a ``#text`` node, or the ``#document`` root."""

    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list["Node"] = field(default_factory=list)
    text: str = ""
    parent: "Node | None" = field(default=None, repr=False, compare=False)

    @property
    def element_children(self) -> list["Node"]:
        """Direct children that are elements (not ``#text``/``#document``)."""
        return [c for c in self.children if not c.tag.startswith("#")]

    def text_content(self) -> str:
        """Recursive joined text of this subtree (in document order)."""
        if self.tag == "#text":
            return self.text
        return self.text + "".join(c.text_content() for c in self.children)

    def get_attribute(self, name: str, default: str | None = None) -> str | None:
        """Return attribute ``name`` (case-insensitive key) or ``default``."""
        if name in self.attrs:
            return self.attrs[name]
        lowered = name.lower()
        if lowered in self.attrs:
            return self.attrs[lowered]
        return default


# ---------------------------------------------------------------------------
# HTML parsing
# ---------------------------------------------------------------------------

def parse_html(src: str) -> Node:
    """Parse ``src`` into a DOM tree rooted at a ``#document`` node.

    Tokenizer + open-element stack:

    * open tags, attributes (double-quoted, single-quoted, unquoted,
      boolean -> ``""``), self-closing ``<tag/>``, void elements (never
      pushed) are supported;
    * ``<!-- ... -->`` comments and ``<!DOCTYPE ...>`` (any ``<!...>``)
      are skipped;
    * a closing tag pops the stack until the matching tag is found
      (auto-closing intermediates); an unmatched closing tag is ignored;
    * EOF auto-closes everything still open;
    * text between tags becomes a ``#text`` child storing the raw segment,
      created only when the segment contains non-whitespace.
    """
    if not isinstance(src, str):
        raise HTMLParseError("parse_html expects a string")
    root = Node(tag="#document")
    stack: list[Node] = [root]
    i = 0
    n = len(src)
    while i < n:
        lt = src.find("<", i)
        if lt == -1:
            _add_text(stack[-1], src[i:])
            break
        if lt > i:
            _add_text(stack[-1], src[i:lt])
            i = lt
        # src[i] == "<" from here on.
        if src.startswith("<!--", i):
            end = src.find("-->", i + 4)
            i = n if end == -1 else end + 3
            continue
        if src.startswith("<!", i) or src.startswith("<?", i):
            end = src.find(">", i + 2)
            i = n if end == -1 else end + 1
            continue
        if src.startswith("</", i):
            end = src.find(">", i + 2)
            if end == -1:
                break
            raw_name = src[i + 2:end].strip().split()
            name = raw_name[0].lower() if raw_name else ""
            if name:
                for depth in range(len(stack) - 1, 0, -1):
                    if stack[depth].tag == name:
                        del stack[depth:]
                        break
                # Unmatched closing tag: ignored.
            i = end + 1
            continue
        # Opening tag: next char must start a tag name.
        if i + 1 >= n or not src[i + 1].isalpha():
            _add_text(stack[-1], "<", force=True)
            i += 1
            continue
        node, self_closing, i = _parse_open_tag(src, i)
        _append(stack[-1], node)
        if not self_closing and node.tag not in VOID_ELEMENTS:
            stack.append(node)
    return root


def _add_text(parent: Node, segment: str, *, force: bool = False) -> None:
    if segment == "":
        return
    if not force and segment.strip() == "":
        return
    _append(parent, Node(tag="#text", text=segment))


def _parse_open_tag(src: str, i: int) -> tuple[Node, bool, int]:
    """Parse ``<tag ...>`` starting at ``i``; return (node, self_closing, next_i)."""
    n = len(src)
    j = i + 1
    start = j
    while j < n and (src[j].isalnum() or src[j] in "-_:"):
        j += 1
    tag = src[start:j].lower()
    attrs: dict[str, str] = {}
    self_closing = False
    while j < n:
        while j < n and src[j].isspace():
            j += 1
        if j >= n:
            break
        if src[j] == ">":
            j += 1
            break
        if src[j] == "/" and j + 1 < n and src[j + 1] == ">":
            self_closing = True
            j += 2
            break
        if src[j] == "/":
            j += 1
            continue
        # Attribute name.
        astart = j
        while j < n and not src[j].isspace() and src[j] not in "=/>":
            j += 1
        name = src[astart:j].lower()
        if not name:
            j += 1
            continue
        while j < n and src[j].isspace():
            j += 1
        value = ""
        if j < n and src[j] == "=":
            j += 1
            while j < n and src[j].isspace():
                j += 1
            if j < n and src[j] in ("\"", "'"):
                quote = src[j]
                j += 1
                vstart = j
                endq = src.find(quote, j)
                if endq == -1:
                    value = src[vstart:]
                    j = n
                else:
                    value = src[vstart:endq]
                    j = endq + 1
            else:
                vstart = j
                while j < n and not src[j].isspace() and src[j] != ">":
                    if src[j] == "/" and j + 1 < n and src[j + 1] == ">":
                        break
                    j += 1
                value = src[vstart:j]
        attrs[name] = value
    return Node(tag=tag, attrs=attrs), self_closing, j


# ---------------------------------------------------------------------------
# CSS parsing
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Rule:
    selectors: tuple[str, ...]
    declarations: dict[str, str]
    order: int


def _parse_declarations(body: str) -> dict[str, str]:
    declarations: dict[str, str] = {}
    for chunk in body.split(";"):
        chunk = chunk.strip()
        if not chunk or ":" not in chunk:
            continue
        prop, _, value = chunk.partition(":")
        prop = prop.strip().lower()
        if not prop:
            continue
        declarations[prop] = value.strip()
    return declarations


_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)


def parse_css(src: str) -> list[Rule]:
    """Parse rulesets ``sel1, sel2 { prop: value; ... }`` into ``Rule``s.

    ``/* */`` comments are stripped first.  Declaration chunks without a
    ``":"`` are skipped.  Unbalanced braces raise :class:`CSSParseError`.
    Rules get ``order`` 0, 1, 2, ... in source order.
    """
    if not isinstance(src, str):
        raise CSSParseError("parse_css expects a string")
    cleaned = _COMMENT_RE.sub("", src)
    rules: list[Rule] = []
    i = 0
    n = len(cleaned)
    while i < n:
        brace = cleaned.find("{", i)
        if brace == -1:
            if cleaned[i:].strip():
                raise CSSParseError("unbalanced braces: missing '{'")
            break
        stray_close = cleaned.find("}", i)
        if stray_close != -1 and stray_close < brace:
            raise CSSParseError("unbalanced braces: unexpected '}'")
        close = cleaned.find("}", brace + 1)
        if close == -1:
            raise CSSParseError("unbalanced braces: missing '}'")
        selector_text = cleaned[i:brace].strip()
        body = cleaned[brace + 1:close]
        if "{" in body:
            raise CSSParseError("unbalanced braces: nested '{'")
        if not selector_text:
            raise CSSParseError("missing selector before '{'")
        selectors = tuple(
            s.strip() for s in selector_text.split(",") if s.strip()
        )
        if selectors:
            rules.append(
                Rule(
                    selectors=selectors,
                    declarations=_parse_declarations(body),
                    order=len(rules),
                )
            )
        i = close + 1
    return rules


# ---------------------------------------------------------------------------
# Selector parsing & matching
# ---------------------------------------------------------------------------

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
    pairs.  The leftmost combinator is ``None``; later ones are ``" "``
    (descendant) or ``">"`` (child) — the combinator joining that compound
    to its left-hand neighbour.
    """

    parts: list[tuple[str | None, Compound]]


# Backwards-friendly internal alias.
_Compound = Compound

_IDENT_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
)


def _read_ident(s: str, i: int) -> tuple[str, int]:
    start = i
    while i < len(s) and s[i] in _IDENT_CHARS:
        i += 1
    return s[start:i], i


def _find_bracket_end(s: str, i: int) -> int:
    quote: str | None = None
    j = i + 1
    while j < len(s):
        c = s[j]
        if quote is not None:
            if c == quote:
                quote = None
        elif c in ("\"", "'"):
            quote = c
        elif c == "]":
            return j
        j += 1
    return -1


_ATTR_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_-]*)\s*(?:=\s*(.*))?$", re.DOTALL
)


def _parse_attr_selector(content: str) -> tuple[str, str | None]:
    m = _ATTR_RE.match(content.strip())
    if not m:
        raise ValueError(f"invalid attribute selector [{content}]")
    name = m.group(1).lower()
    raw = m.group(2)
    if raw is None:
        return name, None
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] in ("\"", "'") and raw[-1] == raw[0]:
        return name, raw[1:-1]
    if raw[:1] in ("\"", "'") or not raw:
        raise ValueError(f"invalid attribute value in [{content}]")
    if any(ch.isspace() for ch in raw) or "\"" in raw or "'" in raw:
        raise ValueError(f"invalid attribute value in [{content}]")
    return name, raw


def _parse_compound(s: str, i: int) -> tuple[Compound, int]:
    n = len(s)
    tag: str | None = None
    id_: str | None = None
    classes: list[str] = []
    attrs: list[tuple[str, str | None]] = []
    if i < n and s[i] == "*":
        tag = "*"
        i += 1
    elif i < n and (s[i].isalpha() or s[i] == "_"):
        ident, i = _read_ident(s, i)
        tag = ident.lower()
    while i < n:
        c = s[i]
        if c == ".":
            ident, j = _read_ident(s, i + 1)
            if not ident:
                raise ValueError("expected class name after '.'")
            classes.append(ident)
            i = j
        elif c == "#":
            ident, j = _read_ident(s, i + 1)
            if not ident:
                raise ValueError("expected id after '#'")
            id_ = ident
            i = j
        elif c == "[":
            end = _find_bracket_end(s, i)
            if end == -1:
                raise ValueError("unterminated attribute selector")
            attrs.append(_parse_attr_selector(s[i + 1:end]))
            i = end + 1
        elif c == ":":
            raise ValueError("pseudo-classes/pseudo-elements are not supported")
        else:
            break
    if tag is None and id_ is None and not classes and not attrs:
        raise ValueError("empty compound selector")
    return Compound(tag=tag, id=id_, classes=tuple(classes), attrs=tuple(attrs)), i


def parse_selector(selector: str) -> Selector:
    """Parse a complex selector into a :class:`Selector`.

    Supports compounds (tag/``*``, ``.class``, ``#id``, ``[attr]``,
    ``[attr=value]`` with optionally quoted value) joined by descendant
    (whitespace) and child (``>``) combinators.  Encountering ``:``
    (pseudo-classes) raises ``ValueError``; empty/invalid selectors too.
    """
    if isinstance(selector, Selector):
        return selector
    if not isinstance(selector, str) or not selector.strip():
        raise ValueError("empty selector")
    s = selector.strip()
    n = len(s)
    i = 0
    parts: list[tuple[str | None, Compound]] = []
    pending: str | None = None  # combinator awaiting its right-hand compound
    while i < n:
        had_ws = False
        while i < n and s[i].isspace():
            had_ws = True
            i += 1
        if i >= n:
            break
        if s[i] == ">":
            if not parts:
                raise ValueError("selector may not start with '>'")
            if pending == ">":
                raise ValueError("double '>' in selector")
            pending = ">"
            i += 1
            continue
        if not parts:
            combinator: str | None = None
        elif pending is not None:
            combinator = pending
        elif had_ws:
            combinator = " "
        else:
            raise ValueError(f"invalid selector near {s[i:]!r}")
        compound, i = _parse_compound(s, i)
        parts.append((combinator, compound))
        pending = None
    if pending == ">":
        raise ValueError("selector may not end with '>'")
    if not parts:
        raise ValueError("empty selector")
    return Selector(parts=parts)


def _specificity_of(sel: Selector) -> tuple[int, int, int]:
    a = b = c = 0
    for _, comp in sel.parts:
        if comp.id is not None:
            a += 1
        b += len(comp.classes) + len(comp.attrs)
        if comp.tag is not None and comp.tag != "*":
            c += 1
    return (a, b, c)


def specificity(selector: str | Selector) -> tuple[int, int, int]:
    """Return ``(ids, classes+attrs, tags)`` summed over all compounds."""
    return _specificity_of(parse_selector(selector))


_MISSING = object()


def _compound_matches(node: Node, comp: Compound) -> bool:
    if node.tag.startswith("#"):
        return False
    if comp.tag is not None and comp.tag != "*" and node.tag != comp.tag:
        return False
    if comp.id is not None and node.get_attribute("id") != comp.id:
        return False
    if comp.classes:
        present = set((node.get_attribute("class") or "").split())
        for cls in comp.classes:
            if cls not in present:
                return False
    for name, value in comp.attrs:
        actual = node.get_attribute(name, _MISSING)  # type: ignore[arg-type]
        if actual is _MISSING:
            return False
        if value is not None and actual != value:
            return False
    return True


def _match_from(node: Node | None, sel: Selector, idx: int) -> bool:
    """Right-to-left match: ``node`` must satisfy ``parts[idx]`` etc."""
    if node is None or node.tag.startswith("#"):
        return False
    if not _compound_matches(node, sel.parts[idx][1]):
        return False
    if idx == 0:
        return True
    combinator = sel.parts[idx][0]
    if combinator == ">":
        parent = node.parent
        if parent is None or parent.tag.startswith("#"):
            return False
        return _match_from(parent, sel, idx - 1)
    # Descendant: any element ancestor may satisfy the left-hand side.
    ancestor = node.parent
    while ancestor is not None and not ancestor.tag.startswith("#"):
        if _match_from(ancestor, sel, idx - 1):
            return True
        ancestor = ancestor.parent
    return False


def matches(node: Node, selector: str | Selector) -> bool:
    """Whether element ``node`` matches ``selector`` (right-to-left).

    ``#text`` (and ``#document``) nodes never match.
    """
    if node is None or node.tag.startswith("#"):
        # Still validate the selector so invalid input raises consistently.
        parse_selector(selector)
        return False
    sel = parse_selector(selector)
    return _match_from(node, sel, len(sel.parts) - 1)


def query_selector_all(root: Node, selector: str | Selector) -> list[Node]:
    """All elements in ``root``'s subtree matching ``selector``.

    Pre-order (document order), elements only.  ``root`` itself is
    included if it is an element that matches.
    """
    sel = parse_selector(selector)  # validate even for an empty tree
    found: list[Node] = []

    def visit(node: Node) -> None:
        if not node.tag.startswith("#") and _match_from(node, sel, len(sel.parts) - 1):
            found.append(node)
        for child in node.children:
            visit(child)

    visit(root)
    return found


# ---------------------------------------------------------------------------
# Cascade
# ---------------------------------------------------------------------------

def computed_style(node: Node, rules: list[Rule]) -> dict[str, str]:
    """Resolve the cascade for ``node`` against ``rules``.

    Rules whose any selector matches apply in ascending
    ``(best_specificity_of_matching_selector, rule.order)`` order, later
    declarations overriding earlier ones; the inline ``style`` attribute
    (parsed with the same declaration rules) overrides everything.
    """
    if node is None or node.tag.startswith("#"):
        return {}
    applicable: list[tuple[tuple[int, int, int], int, dict[str, str]]] = []
    for rule in rules:
        best: tuple[int, int, int] | None = None
        for sel_text in rule.selectors:
            sel = parse_selector(sel_text)
            if _match_from(node, sel, len(sel.parts) - 1):
                spec = _specificity_of(sel)
                if best is None or spec > best:
                    best = spec
        if best is not None:
            applicable.append((best, rule.order, rule.declarations))
    applicable.sort(key=lambda item: (item[0], item[1]))
    style: dict[str, str] = {}
    for _, _, declarations in applicable:
        style.update(declarations)
    inline = node.get_attribute("style")
    if inline:
        style.update(_parse_declarations(inline))
    return style
