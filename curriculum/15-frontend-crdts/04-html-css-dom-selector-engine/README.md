# Lesson 15-04: HTML/CSS Parser, DOM Tree & Selector Matching Engine

**Track:** `15-frontend-crdts` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 01-03

---

## 1. Why This Matters

Every browser starts by doing two things to your source: tokenizing HTML into a
**DOM tree**, and matching CSS selectors against that tree to decide each
element's computed style. `querySelectorAll`, style recalculation after a DOM
mutation, and devtools' "why isn't this rule applying?" all rest on the same
three mechanisms built here: a forgiving tokenizer/stack parser, right-to-left
selector matching, and the specificity cascade. Real HTML is frequently
malformed (unclosed tags, stray closers), so the parser must recover the way
browsers do — auto-close and ignore — rather than reject the document.

---

## 2. Core Mental Model

### 2.1 Tokenize -> tree: an open-element stack

Scan the source once. Text between tags becomes a `#text` child (stored raw;
created only when the segment contains non-whitespace). An opening tag creates
a node, appends it to the stack top, and pushes it — unless it is self-closing
(`<tag/>`) or a **void element** (`area, base, br, col, embed, hr, img, input,
link, meta, source, track, wbr`), which is never pushed. A closing tag pops the
stack until the matching tag is found (auto-closing intermediates); an
unmatched closer is ignored; EOF auto-closes everything left open. Comments
(`<!-- -->`) and `<!DOCTYPE...>` are skipped. Tag/attribute names are
lowercased; attribute values are preserved. Attributes may be double-quoted,
single-quoted, unquoted, or boolean (value `""`).

### 2.2 Matching right-to-left

A selector like `div.card > p a.link` describes the *rightmost* element first.
Checking candidates against the rightmost compound prunes almost everything
immediately: most elements are not `a.link`, so we never walk their ancestors.
Only on a rightmost hit do we follow `parent` pointers leftwards — one step for
`>` (child), or climb until an ancestor fits for whitespace (descendant).

```text
selector:   div.card   >    p        (space)   a.link
parts:      [0]               [1]             [2]      <- match from the right

candidate <a class="link">  --(2) tag+class? yes-->  climb to a <p> ancestor?
      |                                                   | yes (descendant)
      +-- no: reject candidate immediately                v
                                              parent is <p>? --(1) yes -->
                                              its parent is div.card? --(0) yes
                                              => MATCH
```

`#text` and `#document` nodes never match any selector, including `*`.

### 2.3 Specificity and the cascade

Specificity is a tuple `(ids, classes+attributes, tags)` summed over all
compounds (`*` counts 0): `#a .b c` -> `(1, 1, 1)`, `div.x` -> `(0, 1, 1)`.
Tuples compare lexicographically, so one ID outranks any number of classes.
For `computed_style`, each matching rule contributes its declarations at key
`(best_specificity_of_any_matching_selector_in_that_rule, rule.order)`;
applying rules in ascending key order means higher specificity — and, on ties,
later source order — wins. The inline `style` attribute is parsed with the
same declaration rules and overrides everything.

Edge cases: encountering `:` in a selector (pseudo-classes are unsupported)
raises `ValueError`, as do empty/malformed selectors; unbalanced CSS braces
raise `CSSParseError`; declaration chunks without `:` are skipped, not fatal.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 15-04
```

Open `work/15-04/domcss.py` and implement (stdlib only — write the HTML
tokenizer yourself; do **not** use `html.parser`/`xml`/`etree`; `re` is allowed):

1. **`Node`** dataclass — `tag` (lowercase element, `"#text"`, or
   `"#document"`), `attrs: dict[str, str]`, `children: list[Node]`,
   `text: str = ""`, `parent` set when appended (`field(default=None,
   repr=False, compare=False)` to avoid cycles). Helpers:
   `element_children` property (non-`#` children), `text_content()` (recursive
   joined text), `get_attribute(name, default=None)`.
2. **`parse_html(src) -> Node`** — root `"#document"`, per §2.1.
   `HTMLParseError(ValueError)` is defined for malformed input.
3. **`parse_css(src) -> list[Rule]`** — `Rule(selectors, declarations, order)`
   frozen dataclass, `order` 0-based in source order. Strip `/* */` comments;
   split declarations on `;` then the first `:`; skip chunks without `:`;
   unbalanced braces raise `CSSParseError(ValueError)`.
4. **Selector engine** — `parse_selector(selector) -> Selector` with
   `parts: list[(combinator_to_left, compound)]` (leftmost combinator `None`,
   then `" "` descendant or `">"` child). Compounds: tag or `*`, `.class`,
   `#id`, `[attr]`, `[attr=value]` (value optionally quoted). `:` and
   empty/invalid selectors raise `ValueError`.
   `specificity(selector) -> (ids, classes+attrs, tags)`.
   `matches(node, selector) -> bool` — right-to-left via parent pointers.
   `query_selector_all(root, selector) -> list[Node]` — document (pre-order)
   order, elements only, `root` included if it is a matching element.
5. **`computed_style(node, rules) -> dict[str, str]`** — per §2.3; inline
   `style` attribute wins last.

Run the test suite:

```bash
./learn test 15-04
```

---

## 4. Further Reading

- MDN, *CSS selectors* reference — the full selector taxonomy this lesson
  implements a subset of (type, class, ID, attribute, combinators).
- MDN, *Specificity* (CSS cascading and inheritance) — the `(a, b, c)`
  comparison and cascade origin/order rules behind `computed_style`.
- MDN, *Document.querySelectorAll()* — document-order results and the
  selector-list grammar.
- WHATWG HTML Standard, §13.2 "Parsing HTML documents" — the real
  tokenization/tree-construction algorithm this stack parser simplifies.
