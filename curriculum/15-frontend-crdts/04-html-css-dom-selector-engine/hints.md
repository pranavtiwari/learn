# Hints for 15-04: HTML/CSS Parser, DOM Tree & Selector Matching Engine

## Level 1 — Stack Parser & Parent Pointers

Think of `parse_html` as one left-to-right scan plus an explicit stack of
open elements, rooted at a `#document` node:

- text before the next `<`: append a `#text` child to the stack top, but
  only when the segment contains non-whitespace (store it raw);
- `<tag ...>`: build the node, set `child.parent = stack_top` when appending,
  then push it — unless it is self-closing (`/>`) or in the void set
  (`br`, `img`, `input`, ...), which are never pushed;
- `</tag>`: pop until you remove the matching element (this auto-closes
  intermediates like an unclosed `<span>`); if nothing matches, ignore it;
- `<!-- ... -->` and `<!DOCTYPE ...>`: skip to the terminator;
- EOF: whatever remains on the stack is implicitly closed — just stop.

Parent pointers are what make right-to-left selector matching and ancestor
climbs possible later, so set them at append time, and keep `parent` out of
`repr`/`eq` (`compare=False`) or node equality will recurse forever.

## Level 2 — Selector Parsing, Combinators & Specificity

Parse a selector into compounds separated by combinators. Scan left to right,
remembering the combinator that precedes the next compound: whitespace means
descendant (`" "`), `>` means child (`">"`), and whitespace around `>` is
insignificant (`div>p`, `div > p`, `div  p` are all handled by the same loop:
skip whitespace, note it, then check for `>` before starting a compound).

Each compound is an optional tag or `*` followed by any mix of `.class`,
`#id`, and `[attr]` / `[attr=value]` (value optionally single/double quoted —
find the closing `]` while respecting quotes). If you meet `:` outside
brackets, raise `ValueError`: pseudo-classes are deliberately unsupported.
Empty compounds, a leading/trailing `>`, and unterminated `[` are also errors.

Specificity is then a pure fold over the compounds:
`(count of #id, count of .class + [attr], count of tag names)` with `*`
counting as 0 in the third component.

## Level 3 — Right-to-Left Matching & Cascade Order

Match from the rightmost compound against the candidate node:

```python
def match_from(node, parts, idx):
    if node is None or node.tag.startswith("#"):
        return False
    if not compound_matches(node, parts[idx][1]):
        return False
    if idx == 0:
        return True
    if parts[idx][0] == ">":
        return match_from(node.parent, parts, idx - 1)
    node = node.parent                      # descendant: climb
    while node is not None and not node.tag.startswith("#"):
        if match_from(node, parts, idx - 1):
            return True
        node = node.parent
    return False
```

The descendant climb must *retry* the rest of the selector at every ancestor —
matching the immediate parent is not required. `#text`/`#document` nodes fail
the very first check, so they never match, even against `*`.

For the cascade, collect `(best_matching_specificity, rule.order)` for each
rule with at least one matching selector (take the **max** specificity among
that rule's matching selectors), sort ascending, and `update` a dict in that
order. Finally parse the inline `style` attribute with the same declaration
splitter (`;` then first `:`) and update once more so it overrides all rules.
