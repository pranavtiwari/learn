# Lesson 15-04: HTML/CSS Parser, DOM Tree & Selector Matching Engine

**Track:** `15-frontend-crdts` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 01-03

---

## 1. Why This Matters

Every browser engine (Blink, Gecko, WebKit), HTML sanitizer, and headless DOM library (`jsdom`, `happy-dom`) starts with the same two jobs: turning raw markup into a **DOM tree**, and matching CSS selectors against that tree to resolve computed styles. `document.querySelectorAll`, DevTools' "Computed" tab, and style recalculation after DOM mutations all depend on three mechanisms built here: a forgiving stack-based HTML parser, right-to-left selector matching, and the specificity cascade.

Real HTML and CSS punish naive assumptions. Strict XML parsers crash on everyday markup—an unclosed `<p>`, a void `<br>` without a slash, or a stray `</div>`—while browsers recover cleanly using an open-element stack. On the CSS side, matching selectors left-to-right wastes work descending into subtrees that fail at the leaf, and naive rule merging lets a late `* { color: gray }` clobber `#hero .title { color: blue }`. Building this engine from first principles makes browser style performance concrete.

---

## 2. Core Mental Model

### 2.1 Hand-Written HTML Tokenizer & Open-Element Stack

Scan the HTML source in a single forward pass, maintaining an open-element stack initialized with `[Node(tag="#document")]`. At every step, the top of the stack (`stack[-1]`) is the current parent node:

- **Text segments:** Any characters before the next `<` (or EOF) are emitted as a `Node(tag="#text", text=segment)` child **only if** `segment.strip() != ""`. Storing the raw segment preserves meaningful spacing around inline text while dropping pure indentation whitespace. A stray `<` not followed by an ASCII letter (e.g., `a < b`) is treated as literal text.
- **Comments & declarations:** `<!-- ... -->` comments, `<!DOCTYPE ...>`, and `<? ... ?>` processing instructions are skipped cleanly.
- **Opening tags:** Lowercase the tag name and all attribute names while preserving attribute value case. Support double-quoted (`id="main"`), single-quoted (`id='main'`), unquoted (`tabindex=0`), and boolean (`disabled` → `""`) attributes. Append the new `Node` to `stack[-1]`, and push it onto `stack` **unless** it is self-closing (`<tag/>`) or a **void element** (`area`, `base`, `br`, `col`, `embed`, `hr`, `img`, `input`, `link`, `meta`, `source`, `track`, `wbr`), which never accepts children.
- **Closing tags & EOF:** When `</tag>` appears, scan `stack` from top to bottom (excluding `#document` at index `0`) for the nearest matching tag name. If found at `depth`, pop `stack[depth:]` (auto-closing any unclosed intermediate elements); if not found, ignore the stray closing tag. At EOF, anything still open is implicitly closed.

```text
input:  <div><p>hi<span>!</div>
stack:  [#document]
  <div>  -> [#document, div]
  <p>    -> [#document, div, p]
  "hi"   -> p.children += [#text("hi")]
  <span> -> [#document, div, p, span]
  "!"    -> span.children += [#text("!")]
  </div> -> finds "div" at depth 1 -> pops span, p, div -> [#document]
```

### 2.2 Parsing Stylesheets & Complex Selectors

A CSS stylesheet is a sequence of rulesets (`sel1, sel2 { prop: value; ... }`). Strip `/* ... */` comments first, then scan `{` and `}` boundaries:

- Split the selector list before `{` on `,` and strip whitespace; record each `Rule(selectors, declarations, order)` with `order` incremented `0, 1, 2, ...` in source order.
- Split the declaration body on `;`, ignore empty chunks or chunks without `:`, partition on the **first** `:` (preserving colons inside values like URLs), lowercase the property name, and strip surrounding whitespace.

Each selector string parses into a `Selector(parts)` containing `(combinator_to_left, Compound)` pairs from left to right. A `Compound` captures at most one tag or `*`, an optional `#id`, zero or more `.class` names, and zero or more `[attr]` / `[attr=value]` attribute predicates (with optional single or double quotes around `value`). The leftmost part always has `combinator = None`; subsequent parts carry `" "` (descendant) or `">"` (direct child).

### 2.3 Right-to-Left Selector Matching

Why do production browser engines evaluate selectors **right-to-left** instead of left-to-right? Because a complex selector like `div.card > p a.link` describes the target candidate at its **rightmost** compound (`a.link`). Most elements in a document are not `<a class="link">`, so checking the rightmost compound rejects ~99% of candidates in $O(1)$ without ever touching an ancestor. Only on a rightmost hit do we walk upward via `node.parent`:

```text
selector:   div.card   >    p        (space)   a.link
parts:      [0]               [1]             [2]      <- match from the right

candidate <a class="link">  --(2) tag+class? yes-->  climb ancestors for <p>?
      |                                                   | yes (descendant)
      +-- no: reject candidate immediately                v
                                              parent is div.card? --(0) yes => MATCH
```

Notice a subtle backtracking requirement on the `" "` descendant combinator: if an element has two `<p>` ancestors and the closer `<p>` does *not* have a `div.card` parent, the matcher must keep climbing to test higher `<p>` ancestors rather than giving up on the first `<p>` hit. `#text` and `#document` nodes never match any selector, including `*`.

### 2.4 Specificity & the CSS Cascade

Every selector has a 3-tuple specificity `(a, b, c)` summed across all its compounds:

- `a`: count of `#id` selectors
- `b`: count of `.class` selectors plus `[attr]` / `[attr=value]` attribute selectors
- `c`: count of type (tag) selectors (`*` contributes `0`)

| Selector | IDs (`a`) | Classes + Attrs (`b`) | Tags (`c`) | Specificity |
| :--- | :---: | :---: | :---: | :--- |
| `*` | 0 | 0 | 0 | `(0, 0, 0)` |
| `div p` | 0 | 0 | 2 | `(0, 0, 2)` |
| `a.btn[href="/go"]` | 0 | 2 | 1 | `(0, 2, 1)` |
| `#nav > ul.list li.active` | 1 | 2 | 2 | `(1, 2, 2)` |

Because tuples compare lexicographically, one ID outranks any number of classes. To resolve `computed_style(node, rules)`: for each rule that matches `node`, take the **highest** specificity among its matching selectors in that rule's selector list, sort all matching rules by ascending `(best_specificity, rule.order)`, and merge declarations in order so higher specificity—and later source order on exact ties—wins. Finally, parse the element's inline `style` attribute with the same declaration parser and apply it last so inline styles override stylesheet rules.

### 2.5 Failure Modes & Edge Cases

- **Unsupported or malformed selectors:** Any `:`, empty/whitespace selector, leading/trailing/double `>`, unterminated `[...]`, or malformed attribute value raises `ValueError`. `matches(node, selector)` validates `selector` even when `node` is `#text` or `#document`.
- **Malformed CSS rulesets:** Unbalanced or nested braces, missing selectors before `{`, or non-string input raise `CSSParseError(ValueError)`. Declaration chunks without `:` are skipped, not fatal.
- **Document order & cycles:** `query_selector_all` returns matching elements in pre-order (including `root` if it is an element) and validates `selector` even on an empty tree. `Node.parent` sets `repr=False, compare=False` so `repr` and `==` never recurse infinitely.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 15-04
```

Open `work/15-04/domcss.py` and implement the engine in pure Python stdlib (write the HTML tokenizer by hand—do **not** import `html.parser`, `xml`, or `etree`; `re` is allowed):

1. **Data model & errors** — `VOID_ELEMENTS`, `HTMLParseError(ValueError)`, `CSSParseError(ValueError)`, `Rule(selectors, declarations, order)`, `Compound(tag, id, classes, attrs)`, `Selector(parts)`, and `Node(tag, attrs, children, text, parent)` with `element_children`, `text_content()`, and case-insensitive `get_attribute(name, default=None)`.
2. **`parse_html(src) -> Node`** — single-pass tokenizer and open-element stack rooted at `#document`, handling all four attribute forms, self-closing/void elements, comments/`<!DOCTYPE>`, mismatched/unmatched closers, and `#text` nodes.
3. **`parse_css(src) -> list[Rule]`** — strip `/* */` comments, validate braces/selectors, and parse declarations into 0-ordered `Rule`s.
4. **Selector engine** — `parse_selector(selector)`, `specificity(selector)`, `matches(node, selector)` (right-to-left via `parent`), and `query_selector_all(root, selector)` (pre-order elements).
5. **`computed_style(node, rules) -> dict[str, str]`** — cascade resolution ordered by `(best_matching_specificity, rule.order)` with inline `style` applied last.

Run the test suite:

```bash
./learn test 15-04
```

---

## 4. Further Reading

- MDN, *CSS Selectors* reference — the full selector taxonomy this lesson implements a core subset of (type, universal, class, ID, attribute, combinators).
- MDN, *Specificity* (CSS Cascading and Inheritance) — the `(a, b, c)` comparison and source-order tie-breaking behind `computed_style`.
- MDN, *Document.querySelectorAll()* — pre-order document traversal semantics.
- WHATWG HTML Living Standard, §13.2 "Parsing HTML documents" — the production tokenization and open-element stack algorithm this parser distills.
