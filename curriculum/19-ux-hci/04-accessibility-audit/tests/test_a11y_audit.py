from __future__ import annotations

import unittest

from a11y_audit import (
    Color,
    Node,
    Severity,
    audit_accessibility,
    compute_tab_order,
    contrast_ratio,
    parse_hex_color,
    passes_wcag_aa,
    relative_luminance,
)


class TestContrast(unittest.TestCase):
    def test_luminance_and_contrast_endpoints(self) -> None:
        self.assertAlmostEqual(relative_luminance("#000000"), 0.0, places=6)
        self.assertAlmostEqual(relative_luminance("#FFFFFF"), 1.0, places=6)
        self.assertAlmostEqual(contrast_ratio("#000", "#ffffff"), 21.0, places=4)
        self.assertAlmostEqual(contrast_ratio("#336699", "#336699"), 1.0, places=6)
        # Symmetry
        self.assertAlmostEqual(
            contrast_ratio("#123456", "#fedcba"),
            contrast_ratio("#fedcba", "#123456"),
            places=6,
        )

    def test_wcag_aa_normal_vs_large_text(self) -> None:
        # #767676 on #FFFFFF has ratio ~4.54:1 (borderline pass for normal text)
        ratio_pass = contrast_ratio("#767676", "#FFFFFF")
        self.assertTrue(passes_wcag_aa(ratio_pass, large_text=False))

        # #777777 on #FFFFFF has ratio ~4.48:1 (fails normal, passes large)
        ratio_border = contrast_ratio("#777777", "#FFFFFF")
        self.assertFalse(passes_wcag_aa(ratio_border, large_text=False))
        self.assertTrue(passes_wcag_aa(ratio_border, large_text=True))

    def test_invalid_color_raises(self) -> None:
        for bad in ("red", "#12", "#12345", "#GGGGGG"):
            with self.assertRaises(ValueError):
                parse_hex_color(bad)
        with self.assertRaises(ValueError):
            Color(-1, 0, 0)
        with self.assertRaises(ValueError):
            Color(0, 256, 0)


class TestAuditRules(unittest.TestCase):
    def test_accessible_tree_passes_cleanly(self) -> None:
        root = Node(
            node_id="page",
            tag="main",
            bg_color="#FFFFFF",
            fg_color="#111111",
            children=(
                Node(node_id="save-btn", tag="button", text="Save changes"),
                Node(
                    node_id="toast",
                    tag="div",
                    role="status",
                    text="Saved",
                    is_status_region=True,
                    is_status_indicator=True,
                    has_non_color_cue=True,
                ),
                Node(
                    node_id="confirm-dlg",
                    tag="dialog",
                    aria_label="Confirm export",
                    is_overlay=True,
                    escape_dismissible=True,
                ),
                Node(
                    node_id="deco",
                    tag="img",
                    role="presentation",
                ),
            ),
        )
        rep = audit_accessibility(root)
        self.assertTrue(rep.passed)
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.findings, ())
        self.assertEqual(rep.tab_order, ("save-btn",))

    def test_detects_inherited_low_contrast_and_large_text_exception(self) -> None:
        root = Node(
            node_id="card",
            tag="div",
            bg_color="#FFFFFF",
            children=(
                Node(node_id="small-muted", tag="p", text="Hint", fg_color="#777777", font_size_px=14.0),
                Node(node_id="large-muted", tag="p", text="Heading", fg_color="#777777", font_size_px=24.0),
                Node(node_id="bold-muted", tag="p", text="Subhead", fg_color="#777777", font_size_px=19.0, bold=True),
            ),
        )
        rep = audit_accessibility(root)
        contrast_nodes = [f.node_id for f in rep.findings if f.rule == "low-contrast"]
        self.assertEqual(contrast_nodes, ["small-muted"])

    def test_tab_order_focus_ring_and_unfocusable_widget(self) -> None:
        root = Node(
            node_id="form",
            tag="form",
            children=(
                Node(node_id="first", tag="input", aria_label="Email", tabindex=0),
                Node(node_id="second", tag="button", text="Next", tabindex=2, focus_ring_visible=False),
                Node(node_id="third", tag="button", text="Help", tabindex=1),
                Node(node_id="fake-btn", tag="div", role="button", text="Cancel"),
            ),
        )
        self.assertEqual(compute_tab_order(root), ("third", "second", "first"))
        rep = audit_accessibility(root)
        rules_by_node = {(f.node_id, f.rule) for f in rep.findings}
        self.assertIn(("third", "illogical-tab-order"), rules_by_node)
        self.assertIn(("second", "positive-tabindex"), rules_by_node)
        self.assertIn(("second", "missing-focus-ring"), rules_by_node)
        self.assertIn(("fake-btn", "unfocusable-interactive"), rules_by_node)
        self.assertFalse(rep.passed)

    def test_overlay_escape_aria_live_and_color_only(self) -> None:
        root = Node(
            node_id="app",
            tag="div",
            children=(
                Node(node_id="modal", tag="dialog", escape_dismissible=False),
                Node(node_id="bad-role", tag="div", role="superbutton", text="Go"),
                Node(node_id="redundant", tag="button", role="button", text="OK"),
                Node(node_id="icon-btn", tag="button"),
                Node(node_id="live", tag="div", text="Uploading", is_status_region=True),
                Node(
                    node_id="dot",
                    tag="span",
                    is_status_indicator=True,
                    has_non_color_cue=False,
                ),
            ),
        )
        rep = audit_accessibility(root)
        rules = {(f.node_id, f.rule, f.severity) for f in rep.findings}
        self.assertIn(("modal", "overlay-missing-escape", Severity.ERROR), rules)
        self.assertIn(("modal", "missing-accessible-name", Severity.ERROR), rules)
        self.assertIn(("bad-role", "invalid-aria-role", Severity.ERROR), rules)
        self.assertIn(("redundant", "redundant-aria-role", Severity.WARNING), rules)
        self.assertIn(("icon-btn", "missing-accessible-name", Severity.ERROR), rules)
        self.assertIn(("live", "missing-live-region", Severity.ERROR), rules)
        self.assertIn(("dot", "color-only-status", Severity.ERROR), rules)
        self.assertFalse(rep.passed)

    def test_warning_only_does_not_fail_passed(self) -> None:
        root = Node(node_id="nav", tag="nav", role="navigation")
        rep = audit_accessibility(root)
        self.assertTrue(rep.passed)
        self.assertEqual(rep.score, 95)
        self.assertEqual(len(rep.findings), 1)
        self.assertEqual(rep.findings[0].rule, "redundant-aria-role")


if __name__ == "__main__":
    unittest.main()
