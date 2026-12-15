import unittest

from domcss import (
    CSSParseError,
    HTMLParseError,
    Node,
    Rule,
    Selector,
    computed_style,
    matches,
    parse_css,
    parse_html,
    parse_selector,
    query_selector_all,
    specificity,
)


def elements(root, tag=None):
    out = []
    def visit(n):
        if not n.tag.startswith("#") and (tag is None or n.tag == tag):
            out.append(n)
        for c in n.children:
            visit(c)
    visit(root)
    return out


class TestHTMLParsing(unittest.TestCase):
    def test_nested_and_root(self):
        root = parse_html("<html><body><p>Hello</p><p>World</p></body></html>")
        self.assertEqual(root.tag, "#document")
        self.assertIsNone(root.parent)
        html = root.element_children[0]
        self.assertEqual(html.tag, "html")
        body = html.element_children[0]
        self.assertEqual([p.tag for p in body.element_children], ["p", "p"])
        self.assertEqual(body.element_children[0].text_content(), "Hello")
        self.assertIs(body.parent, html)
        self.assertIs(body.element_children[0].parent, body)

    def test_tag_and_attr_names_lowercased_values_preserved(self):
        root = parse_html('<DIV CLASS="Box" ID="Main">x</DIV>')
        div = root.element_children[0]
        self.assertEqual(div.tag, "div")
        self.assertEqual(div.get_attribute("class"), "Box")
        self.assertEqual(div.get_attribute("id"), "Main")

    def test_all_attribute_quoting_forms(self):
        root = parse_html(
            """<div a="double" b='single' c=unquoted d e = "spaced">x</div>"""
        )
        div = root.element_children[0]
        self.assertEqual(div.attrs["a"], "double")
        self.assertEqual(div.attrs["b"], "single")
        self.assertEqual(div.attrs["c"], "unquoted")
        self.assertEqual(div.attrs["d"], "")  # boolean attribute
        self.assertEqual(div.attrs["e"], "spaced")
        self.assertEqual(div.get_attribute("missing"), None)
        self.assertEqual(div.get_attribute("missing", "fallback"), "fallback")

    def test_quoted_value_may_contain_gt(self):
        root = parse_html('<div title="a > b">x</div>')
        div = root.element_children[0]
        self.assertEqual(div.get_attribute("title"), "a > b")
        self.assertEqual(div.text_content(), "x")

    def test_void_elements_never_parents(self):
        root = parse_html('<p>one<br>two</p><img src="x.png"><hr><p>after</p>')
        ps = elements(root, "p")
        self.assertEqual(len(ps), 2)
        self.assertEqual(ps[0].text_content(), "onetwo")
        self.assertEqual([c.tag for c in ps[0].element_children], ["br"])
        img = elements(root, "img")[0]
        self.assertEqual(img.children, [])
        self.assertEqual([n.tag for n in root.element_children],
                         ["p", "img", "hr", "p"])
        # The element after void elements is a sibling, not a child.
        self.assertIs(ps[1].parent, root)

    def test_void_with_boolean_and_unquoted_attrs(self):
        root = parse_html("<input type=text disabled><input type='checkbox' checked>")
        inputs = elements(root, "input")
        self.assertEqual(inputs[0].attrs, {"type": "text", "disabled": ""})
        self.assertEqual(inputs[1].attrs, {"type": "checkbox", "checked": ""})

    def test_self_closing(self):
        root = parse_html('<div><custom a="1"/><span>x</span></div><br/>')
        div = elements(root, "div")[0]
        self.assertEqual([c.tag for c in div.element_children], ["custom", "span"])
        self.assertEqual(elements(root, "custom")[0].children, [])
        self.assertEqual([n.tag for n in root.element_children], ["div", "br"])

    def test_unquoted_value_before_self_close_slash(self):
        root = parse_html("<img src=pic.png/>")
        self.assertEqual(elements(root, "img")[0].get_attribute("src"), "pic.png")

    def test_comments_and_doctype_skipped(self):
        root = parse_html(
            "<!DOCTYPE html><!-- <p>hidden</p> --><p>shown<!-- inner --></p>"
        )
        ps = elements(root, "p")
        self.assertEqual(len(ps), 1)
        self.assertEqual(ps[0].text_content(), "shown")

    def test_auto_close_on_mismatched_closing_tag(self):
        root = parse_html("<div><span>hello</div><p>after</p>")
        self.assertEqual([n.tag for n in root.element_children], ["div", "p"])
        div = root.element_children[0]
        self.assertEqual([c.tag for c in div.element_children], ["span"])
        self.assertEqual(div.text_content(), "hello")
        self.assertIs(elements(root, "span")[0].parent, div)

    def test_unmatched_closing_tag_ignored(self):
        root = parse_html("</b><p>hi</p></div>")
        self.assertEqual([n.tag for n in root.element_children], ["p"])
        self.assertEqual(root.element_children[0].text_content(), "hi")

    def test_eof_auto_closes(self):
        root = parse_html("<div><p>never closed")
        div = root.element_children[0]
        self.assertEqual(div.tag, "div")
        self.assertEqual(div.element_children[0].tag, "p")
        self.assertEqual(div.text_content(), "never closed")

    def test_text_nodes_raw_and_whitespace_only_skipped(self):
        root = parse_html("<div>   <p>Hello <b>world</b>!</p>   </div>")
        div = root.element_children[0]
        # Whitespace-only segments create no text nodes.
        self.assertEqual([c.tag for c in div.children], ["p"])
        p = div.element_children[0]
        self.assertEqual(p.text_content(), "Hello world!")
        texts = [c for c in p.children if c.tag == "#text"]
        self.assertEqual(texts[0].text, "Hello ")  # raw segment preserved
        self.assertEqual(texts[0].parent, p)

    def test_text_content_recursive(self):
        root = parse_html("<div>a<span>b<i>c</i></span>d</div>tail")
        div = root.element_children[0]
        self.assertEqual(div.text_content(), "abcd")
        self.assertEqual(root.text_content(), "abcdtail")

    def test_empty_and_text_only_documents(self):
        self.assertEqual(parse_html("").element_children, [])
        root = parse_html("just text")
        self.assertEqual(root.element_children, [])
        self.assertEqual(root.text_content(), "just text")

    def test_errors_are_value_errors(self):
        self.assertTrue(issubclass(HTMLParseError, ValueError))
        self.assertTrue(issubclass(CSSParseError, ValueError))

    def test_node_equality_ignores_parent_cycle(self):
        root = parse_html("<div><p>x</p></div>")
        div = root.element_children[0]
        # repr/eq must terminate despite parent pointers.
        self.assertIn("div", repr(div))
        same_shape = parse_html("<div><p>x</p></div>").element_children[0]
        self.assertEqual(div, same_shape)


class TestCSSParsing(unittest.TestCase):
    def test_multiple_selectors_and_declarations(self):
        rules = parse_css("h1, h2.x { color: red; font-size: 12px; } p { margin: 0 }")
        self.assertEqual(len(rules), 2)
        self.assertEqual(rules[0].selectors, ("h1", "h2.x"))
        self.assertEqual(rules[0].declarations,
                         {"color": "red", "font-size": "12px"})
        self.assertEqual(rules[0].order, 0)
        self.assertEqual(rules[1].selectors, ("p",))
        self.assertEqual(rules[1].order, 1)

    def test_comments_stripped(self):
        rules = parse_css("/* lead */ p /* mid */ { color: /* in */ blue; } /* tail */")
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0].declarations, {"color": "blue"})

    def test_invalid_declaration_chunks_skipped(self):
        rules = parse_css("p { color: red; nonsense; ; width: 1px }")
        self.assertEqual(rules[0].declarations, {"color": "red", "width": "1px"})

    def test_value_may_contain_colon_and_later_duplicate_wins(self):
        rules = parse_css("a { background: url(http://x); color: red; color: green }")
        self.assertEqual(rules[0].declarations["background"], "url(http://x)")
        self.assertEqual(rules[0].declarations["color"], "green")

    def test_unbalanced_braces_raise(self):
        with self.assertRaises(CSSParseError):
            parse_css("p { color: red;")
        with self.assertRaises(CSSParseError):
            parse_css("p color: red; }")
        with self.assertRaises(CSSParseError):
            parse_css("p { color: red; } }")

    def test_empty_css(self):
        self.assertEqual(parse_css(""), [])
        self.assertEqual(parse_css("  /* only a comment */ "), [])


HTML_FIXTURE = """
<div id="main" class="wrapOuter page">
  <section class="card featured" data-kind="news">
    <h2 class="title big" id="headline">Headline</h2>
    <p class="body">First <a href="/x" class="link ext">link</a></p>
  </section>
  <section class="card" data-kind="blog">
    <p class="body">Second</p>
    <input type="text" disabled>
  </section>
  <p id="direct" class="body">Direct child</p>
</div>
"""


class TestSelectors(unittest.TestCase):
    def setUp(self):
        self.root = parse_html(HTML_FIXTURE)

    def test_parse_selector_structure(self):
        sel = parse_selector("div > .card p")
        self.assertIsInstance(sel, Selector)
        self.assertEqual([c for c, _ in sel.parts], [None, ">", " "])
        self.assertEqual(len(sel.parts), 3)

    def test_tag_class_id_and_compounds(self):
        h2 = elements(self.root, "h2")[0]
        self.assertTrue(matches(h2, "h2"))
        self.assertTrue(matches(h2, ".title"))
        self.assertTrue(matches(h2, "#headline"))
        self.assertTrue(matches(h2, "h2.title"))
        self.assertTrue(matches(h2, "h2.title.big#headline"))
        self.assertTrue(matches(h2, ".big.title"))
        self.assertFalse(matches(h2, "h3"))
        self.assertFalse(matches(h2, ".missing"))
        self.assertFalse(matches(h2, "#nope"))
        self.assertFalse(matches(h2, "h2.body"))
        self.assertFalse(matches(h2, "p.title"))

    def test_attribute_selectors(self):
        sections = elements(self.root, "section")
        self.assertTrue(matches(sections[0], "[data-kind]"))
        self.assertTrue(matches(sections[0], "[data-kind=news]"))
        self.assertTrue(matches(sections[0], '[data-kind="news"]'))
        self.assertTrue(matches(sections[0], "[data-kind='news']"))
        self.assertFalse(matches(sections[0], "[data-kind=blog]"))
        self.assertFalse(matches(sections[0], "[data-missing]"))
        self.assertTrue(matches(sections[0], "section.card[data-kind=news]"))
        inp = elements(self.root, "input")[0]
        self.assertTrue(matches(inp, "[disabled]"))
        self.assertTrue(matches(inp, "input[type=text]"))
        self.assertFalse(matches(inp, "[type=checkbox]"))

    def test_universal(self):
        h2 = elements(self.root, "h2")[0]
        self.assertTrue(matches(h2, "*"))
        self.assertTrue(matches(h2, "*.title"))
        self.assertTrue(matches(h2, "div *"))
        self.assertEqual(len(query_selector_all(self.root, "*")),
                         len(elements(self.root)))

    def test_descendant_vs_child(self):
        direct = query_selector_all(self.root, "#direct")[0]
        bodies = query_selector_all(self.root, "p.body")
        # descendant: all three p.body under #main; child: only the direct one
        self.assertEqual(len(query_selector_all(self.root, "div p")), 3)
        self.assertEqual(query_selector_all(self.root, "div > p"), [direct])
        nested = [p for p in bodies if p is not direct]
        for p in nested:
            self.assertTrue(matches(p, "div p"))
            self.assertFalse(matches(p, "div > p"))
            self.assertTrue(matches(p, "section > p"))
        self.assertTrue(matches(direct, "div > p"))
        self.assertFalse(matches(direct, "section > p"))
        self.assertTrue(matches(direct, "div>p"))  # no spaces needed
        self.assertTrue(matches(direct, "div   >   p"))

    def test_multi_level_descendant_chains(self):
        a = elements(self.root, "a")[0]
        self.assertTrue(matches(a, "div section p a"))
        self.assertTrue(matches(a, "div a"))
        self.assertTrue(matches(a, "#main .featured .link"))
        self.assertFalse(matches(a, "div > a"))
        self.assertFalse(matches(a, "section > a"))

    def test_specificity(self):
        self.assertEqual(specificity("#a .b c"), (1, 1, 1))
        self.assertEqual(specificity("div.x"), (0, 1, 1))
        self.assertEqual(specificity("*"), (0, 0, 0))
        self.assertEqual(specificity("*.x"), (0, 1, 0))
        self.assertEqual(specificity("#a #b"), (2, 0, 0))
        self.assertEqual(specificity("ul li.active"), (0, 1, 2))
        self.assertEqual(specificity("div#a.x[y]"), (1, 2, 1))
        self.assertEqual(specificity("[disabled]"), (0, 1, 0))
        self.assertEqual(specificity("div > p"), (0, 0, 2))

    def test_invalid_selectors_raise(self):
        for bad in ["", "   ", "div:hover", "a::before", "p:first-child",
                    "div >", "> div", "div > > p", "[attr", "div..x", "#"]:
            with self.assertRaises(ValueError, msg=bad):
                parse_selector(bad)
        with self.assertRaises(ValueError):
            specificity(":hover")
        with self.assertRaises(ValueError):
            matches(elements(self.root, "p")[0], "p:hover")
        with self.assertRaises(ValueError):
            query_selector_all(self.root, ":hover")

    def test_query_document_order_and_elements_only(self):
        got = query_selector_all(self.root, "p")
        self.assertEqual([p.text_content() for p in got][:2],
                         ["First link", "Second"])
        self.assertEqual(got[-1].get_attribute("id"), "direct")
        tags = [n.tag for n in query_selector_all(self.root, "*")]
        self.assertNotIn("#text", tags)
        # Pre-order: parents before their descendants.
        div = query_selector_all(self.root, "div")[0]
        self.assertEqual(query_selector_all(self.root, "*")[0], div)
        self.assertEqual(query_selector_all(self.root, ".nonexistent"), [])

    def test_query_section_order(self):
        cards = query_selector_all(self.root, ".card")
        self.assertEqual([c.get_attribute("data-kind") for c in cards],
                         ["news", "blog"])

    def test_text_and_document_never_match(self):
        p = elements(self.root, "p")[0]
        text_node = [c for c in p.children if c.tag == "#text"][0]
        self.assertFalse(matches(text_node, "*"))
        self.assertFalse(matches(text_node, "p"))
        self.assertFalse(matches(self.root, "*"))
        self.assertTrue(all(n.tag != "#text"
                            for n in query_selector_all(self.root, "*")))


class TestCascade(unittest.TestCase):
    def node(self, html):
        return parse_html(html).element_children[0]

    def test_later_equal_specificity_wins(self):
        n = self.node('<p class="x">hi</p>')
        rules = parse_css(".x { color: red } .x { color: blue }")
        self.assertEqual(computed_style(n, rules), {"color": "blue"})

    def test_higher_specificity_wins_over_order(self):
        n = self.node('<p id="hero" class="x">hi</p>')
        # ID rule comes first but outranks the later class rule.
        rules = parse_css("#hero { color: red } .x { color: blue; margin: 1px }")
        self.assertEqual(computed_style(n, rules),
                         {"color": "red", "margin": "1px"})

    def test_tag_beats_universal_and_class_beats_tag(self):
        n = self.node('<p class="x">hi</p>')
        rules = parse_css("* { color: black } p { color: grey } .x { color: green }")
        self.assertEqual(computed_style(n, rules)["color"], "green")
        rules = parse_css("* { color: black } p { color: grey }")
        self.assertEqual(computed_style(n, rules)["color"], "grey")

    def test_best_matching_selector_in_rule_counts(self):
        n = self.node('<p id="hero" class="x">hi</p>')
        # Rule 0 matches via #hero (1,0,0), so it beats the later .x rule.
        rules = parse_css("p, #hero { color: red } .x { color: blue }")
        self.assertEqual(computed_style(n, rules)["color"], "red")

    def test_nonmatching_rules_ignored_and_decls_merge(self):
        n = self.node('<p class="x">hi</p>')
        rules = parse_css("span { color: red } .x { color: blue } p { margin: 0 }")
        self.assertEqual(computed_style(n, rules),
                         {"color": "blue", "margin": "0"})

    def test_inline_style_wins_over_all(self):
        n = self.node('<p id="hero" style="color: purple; font-weight: bold">hi</p>')
        rules = parse_css("#hero { color: red; font-weight: normal; margin: 0 }")
        self.assertEqual(
            computed_style(n, rules),
            {"color": "purple", "font-weight": "bold", "margin": "0"},
        )

    def test_descendant_rule_specificity_sums(self):
        root = parse_html('<div id="wrap"><p class="x">hi</p></div>')
        p = elements(root, "p")[0]
        rules = parse_css(".x { color: blue } #wrap p { color: red }")
        self.assertEqual(computed_style(p, rules)["color"], "red")

    def test_rule_objects_directly(self):
        n = self.node('<p id="a">hi</p>')
        rules = [Rule(selectors=("#a",), declarations={"color": "red"}, order=0)]
        self.assertEqual(computed_style(n, rules), {"color": "red"})

    def test_text_node_has_no_style(self):
        root = parse_html("<p>hi</p>")
        text_node = root.element_children[0].children[0]
        self.assertEqual(text_node.tag, "#text")
        rules = parse_css("* { color: red }")
        self.assertEqual(computed_style(text_node, rules), {})

    def test_no_rules(self):
        n = self.node("<p>hi</p>")
        self.assertEqual(computed_style(n, []), {})


if __name__ == "__main__":
    unittest.main()
