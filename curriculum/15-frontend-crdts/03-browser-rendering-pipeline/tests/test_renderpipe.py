import unittest

from renderpipe import (
    FRAME_BUDGET_MS,
    Box,
    FrameEvent,
    PaintOp,
    Rect,
    RenderTree,
    Style,
    analyze_frame,
    build_display_list,
    detect_layout_thrashing,
    layout_box,
)


def _events(*kinds):
    return [FrameEvent(kind, float(i * 4)) for i, kind in enumerate(kinds)]


def _two_sibling_tree():
    s1c = Box("s1c", Style(width=10, height=5))
    s1 = Box("s1", Style(), [s1c])
    s2c = Box("s2c", Style(width=10, height=5))
    s2 = Box("s2", Style(), [s2c])
    root = Box("root", Style(width=100), [s1, s2])
    return root, s1, s1c, s2, s2c


class TestValidation(unittest.TestCase):
    def test_style_rejects_bad_display_and_negatives(self):
        with self.assertRaises(ValueError):
            Style(display="inline")
        with self.assertRaises(ValueError):
            Style(padding=-1)
        with self.assertRaises(ValueError):
            Style(margin=-2)
        with self.assertRaises(ValueError):
            Style(width=-1)
        with self.assertRaises(ValueError):
            Style(height=-1)
        # Zero / None are fine.
        Style(width=0, height=0, padding=0, margin=0, display="flex")

    def test_box_rejects_empty_id(self):
        with self.assertRaises(ValueError):
            Box("")
        self.assertEqual(Box("ok").children, [])

    def test_op_and_event_reject_bad_kind(self):
        with self.assertRaises(ValueError):
            PaintOp("border", "b", Rect(0, 0, 1, 1))
        with self.assertRaises(ValueError):
            FrameEvent("scroll", 0.0)


class TestBlockLayout(unittest.TestCase):
    def test_block_stacking_exact_rects(self):
        a = Box("a", Style(height=10, padding=2, margin=3))
        b = Box("b", Style(height=20, padding=1, margin=4))
        root = Box("root", Style(width=100, padding=5), [a, b])
        rects = layout_box(root, 999)  # explicit root width wins
        # root: content 100 wide at (5,5); pad box 110 wide.
        # a: content w = 100 - 2*3 - 2*2 = 90 -> pad 94; x=5+3, y=5+3; h=10+4
        # a outer h = 14+6 = 20 -> b cursor y = 25
        # b: content w = 100 - 2*4 - 2*1 = 90 -> pad 92; x=5+4, y=25+4; h=20+2
        # b outer h = 22+8 = 30 -> root content h = 50 -> pad 60
        self.assertEqual(rects["root"], Rect(0, 0, 110, 60))
        self.assertEqual(rects["a"], Rect(8, 8, 94, 14))
        self.assertEqual(rects["b"], Rect(9, 29, 92, 22))

    def test_auto_width_subtracts_margin_and_padding(self):
        root = Box("root", Style(padding=10, margin=5))
        rects = layout_box(root, 200)
        # content w = 200 - 2*5 - 2*10 = 170 -> pad 190; leaf auto h=0 -> pad 20
        self.assertEqual(rects["root"], Rect(5, 5, 190, 20))

    def test_auto_width_clamped_at_zero(self):
        root = Box("root", Style(padding=5, margin=10))
        rects = layout_box(root, 10)
        # content w = max(0, 10 - 20 - 10) = 0 -> pad 10
        self.assertEqual(rects["root"], Rect(10, 10, 10, 10))

    def test_explicit_width_and_height_override(self):
        child = Box("c", Style(width=10, height=100))
        root = Box("root", Style(width=50, height=7, padding=3), [child])
        rects = layout_box(root, 500)
        # root content height stays 7 despite the 100-tall child (overflow)
        self.assertEqual(rects["root"], Rect(0, 0, 56, 13))
        self.assertEqual(rects["c"], Rect(3, 3, 10, 100))

    def test_nested_padding_offsets(self):
        leaf = Box("leaf", Style(width=10, height=10, padding=1, margin=1))
        mid = Box("mid", Style(padding=5, margin=2), [leaf])
        root = Box("root", Style(width=100, padding=10), [mid])
        rects = layout_box(root, 0)
        # mid: content w = 100 - 4 - 10 = 86 -> pad 96; at (10+2, 10+2)
        # leaf outer h = 12 + 2 = 14 -> mid pad h = 14 + 10 = 24
        # root content h = 24 + 4 = 28 -> pad h = 48, pad w = 120
        self.assertEqual(rects["leaf"], Rect(18, 18, 12, 12))
        self.assertEqual(rects["mid"], Rect(12, 12, 96, 24))
        self.assertEqual(rects["root"], Rect(0, 0, 120, 48))

    def test_leaf_auto_height_zero(self):
        root = Box("root", Style(width=40), [Box("leaf", Style(), text="hi")])
        rects = layout_box(root, 40)
        self.assertEqual(rects["leaf"], Rect(0, 0, 40, 0))
        self.assertEqual(rects["root"], Rect(0, 0, 40, 0))


class TestFlexLayout(unittest.TestCase):
    def test_flex_row_positions_and_row_height(self):
        f1 = Box("f1", Style(width=30, height=10, padding=2, margin=5))
        f2 = Box("f2", Style(width=20, height=25, margin=3))
        f3 = Box("f3", Style(height=5, padding=1, margin=2))  # no width
        root = Box("root", Style(width=200, display="flex"), [f1, f2, f3])
        rects = layout_box(root, 500)
        # f1: pad 34x14 at (5,5), outer 44x24
        # f2: x = 44+3 = 47, pad 20x25, outer 26x31
        # f3: no explicit width -> content 0, pad 2x7 at x=(44+26)+2, outer 6x11
        # row height = max(24, 31, 11) = 31
        self.assertEqual(rects["f1"], Rect(5, 5, 34, 14))
        self.assertEqual(rects["f2"], Rect(47, 3, 20, 25))
        self.assertEqual(rects["f3"], Rect(72, 2, 2, 7))
        self.assertEqual(rects["root"], Rect(0, 0, 200, 31))

    def test_empty_flex_height_zero(self):
        root = Box("root", Style(width=80, display="flex", padding=3))
        rects = layout_box(root, 80)
        self.assertEqual(rects["root"], Rect(0, 0, 86, 6))


class TestDisplayList(unittest.TestCase):
    def test_preorder_background_and_text_ops(self):
        a1 = Box("a1", Style(width=10, height=5))
        a = Box("a", Style(width=20, height=10), [a1], text="hello")
        b = Box("b", Style(width=10, height=5), text="world")
        root = Box("root", Style(width=100), [a, b])
        rects = layout_box(root, 100)
        ops = build_display_list(root, rects)
        self.assertEqual(
            [(op.kind, op.box_id) for op in ops],
            [
                ("background", "root"),
                ("background", "a"),
                ("text", "a"),
                ("background", "a1"),
                ("background", "b"),
                ("text", "b"),
            ],
        )
        for op in ops:
            self.assertEqual(op.rect, rects[op.box_id])

    def test_missing_rect_raises_key_error(self):
        root = Box("root", Style(width=10, height=10))
        with self.assertRaises(KeyError):
            build_display_list(root, {})


class TestRenderTreeInvalidation(unittest.TestCase):
    def test_layout_caches_and_clears_dirty(self):
        root, s1, s1c, s2, s2c = _two_sibling_tree()
        tree = RenderTree(root)
        rects = tree.layout(100)
        self.assertEqual(rects["s2"], Rect(0, 5, 100, 5))
        tree.invalidate("s1", "layout")
        self.assertTrue(tree.is_dirty("s1"))
        tree.layout(100)  # fresh full layout clears marks
        self.assertFalse(tree.is_dirty("s1"))

    def test_paint_only_invalidation_relayouts_nothing(self):
        root, s1, s1c, s2, s2c = _two_sibling_tree()
        tree = RenderTree(root)
        tree.layout(100)
        tree.invalidate("s1c", "paint")
        self.assertTrue(tree.is_dirty("s1c"))
        self.assertFalse(tree.is_dirty("s1"))
        self.assertEqual(tree.relayout(), set())
        self.assertFalse(tree.is_dirty("s1c"))

    def test_layout_invalidation_returns_only_that_subtree(self):
        root, s1, s1c, s2, s2c = _two_sibling_tree()
        tree = RenderTree(root)
        tree.layout(100)
        s1c.style = Style(width=10, height=15)
        tree.invalidate("s1", "layout")
        self.assertTrue(tree.is_dirty("s1c"))  # descendant of dirty root
        self.assertFalse(tree.is_dirty("s2"))
        self.assertEqual(tree.relayout(), {"s1", "s1c"})
        self.assertFalse(tree.is_dirty("s1"))
        # Geometry was fully recomputed: s2 shifted down even though it
        # is not in the reported affected set (documented simplification).
        self.assertEqual(tree.layout(100)["s2"], Rect(0, 15, 100, 5))

    def test_style_invalidation_behaves_like_layout(self):
        root, s1, s1c, s2, s2c = _two_sibling_tree()
        tree = RenderTree(root)
        tree.layout(100)
        tree.invalidate("s2", "style")
        self.assertEqual(tree.relayout(), {"s2", "s2c"})

    def test_no_invalidation_relayout_is_empty(self):
        root, *_ = _two_sibling_tree()
        tree = RenderTree(root)
        tree.layout(100)
        self.assertEqual(tree.relayout(), set())

    def test_unknown_id_and_bad_kind_errors(self):
        root, *_ = _two_sibling_tree()
        tree = RenderTree(root)
        with self.assertRaises(KeyError):
            tree.invalidate("nope", "layout")
        with self.assertRaises(ValueError):
            tree.invalidate("s1", "geometry")
        with self.assertRaises(KeyError):
            tree.is_dirty("nope")


class TestThrashing(unittest.TestCase):
    def test_write_read_write_read_flags_both_reads(self):
        events = _events("style_write", "layout_read", "style_write", "layout_read")
        self.assertEqual(detect_layout_thrashing(events), [1, 3])

    def test_batched_reads_then_writes_flags_none(self):
        events = _events("layout_read", "layout_read", "style_write", "style_write")
        self.assertEqual(detect_layout_thrashing(events), [])

    def test_only_first_read_after_write_flagged(self):
        events = _events("layout_read", "style_write", "layout_read", "layout_read")
        self.assertEqual(detect_layout_thrashing(events), [2])

    def test_multiple_writes_then_reads_flag_first_read_only(self):
        events = _events("style_write", "style_write", "layout_read", "layout_read")
        self.assertEqual(detect_layout_thrashing(events), [2])

    def test_paint_does_not_reset_pending_write(self):
        events = _events("style_write", "paint", "layout_read")
        self.assertEqual(detect_layout_thrashing(events), [2])

    def test_empty_and_paint_only(self):
        self.assertEqual(detect_layout_thrashing([]), [])
        self.assertEqual(detect_layout_thrashing(_events("paint", "paint")), [])


class TestFrameReport(unittest.TestCase):
    def test_duration_over_budget(self):
        events = [FrameEvent("paint", 0.0), FrameEvent("paint", 20.0)]
        report = analyze_frame(events)
        self.assertEqual(report.duration_ms, 20.0)
        self.assertFalse(report.within_budget)
        self.assertEqual(report.event_count, 2)
        self.assertEqual(report.thrash_indices, [])

    def test_duration_exactly_at_budget_is_within(self):
        events = [FrameEvent("paint", 100.0), FrameEvent("paint", 100.0 + FRAME_BUDGET_MS)]
        report = analyze_frame(events)
        self.assertAlmostEqual(report.duration_ms, FRAME_BUDGET_MS)
        self.assertTrue(report.within_budget)

    def test_fewer_than_two_events_duration_zero(self):
        self.assertEqual(analyze_frame([]).duration_ms, 0.0)
        self.assertEqual(analyze_frame([]).event_count, 0)
        self.assertTrue(analyze_frame([]).within_budget)
        single = analyze_frame([FrameEvent("style_write", 5.0)])
        self.assertEqual(single.duration_ms, 0.0)
        self.assertEqual(single.event_count, 1)

    def test_report_includes_thrash_indices(self):
        events = [
            FrameEvent("style_write", 0.0),
            FrameEvent("layout_read", 4.0),
            FrameEvent("paint", 8.0),
        ]
        report = analyze_frame(events)
        self.assertEqual(report.thrash_indices, [1])
        self.assertEqual(report.duration_ms, 8.0)
        self.assertTrue(report.within_budget)


if __name__ == "__main__":
    unittest.main()
