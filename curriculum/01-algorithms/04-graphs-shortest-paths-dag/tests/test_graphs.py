import unittest

from graphs import (
    CycleError,
    DiGraph,
    astar,
    condensation,
    dijkstra,
    find_cycle,
    shortest_path,
    strongly_connected_components,
    topological_sort,
)


def edge_set(g):
    return {(u, v) for u, v, _w in g.out_edges()}


def assert_valid_cycle(testcase, g, cycle):
    testcase.assertIsNotNone(cycle)
    testcase.assertGreaterEqual(len(cycle), 1)
    testcase.assertEqual(len(set(cycle)), len(cycle), "cycle repeats a node")
    es = edge_set(g)
    for i, u in enumerate(cycle):
        v = cycle[(i + 1) % len(cycle)]
        testcase.assertIn((u, v), es, f"missing edge {u!r} -> {v!r} in witness")


def assert_valid_path(testcase, g, path, source, target):
    testcase.assertTrue(path, "path must be non-empty")
    testcase.assertEqual(path[0], source)
    testcase.assertEqual(path[-1], target)
    wmap = {(u, v): w for u, v, w in g.out_edges()}
    total = 0.0
    for u, v in zip(path, path[1:]):
        testcase.assertIn((u, v), wmap, f"missing edge {u!r} -> {v!r}")
        total += wmap[(u, v)]
    return total


def grid_graph(n=3):
    """n x n grid, nodes 'x,y', unit-weight edges in both directions."""
    g = DiGraph()
    def name(x, y):
        return f"{x},{y}"
    for x in range(n):
        for y in range(n):
            g.add_node(name(x, y))
            if x + 1 < n:
                g.add_edge(name(x, y), name(x + 1, y), 1.0)
                g.add_edge(name(x + 1, y), name(x, y), 1.0)
            if y + 1 < n:
                g.add_edge(name(x, y), name(x, y + 1), 1.0)
                g.add_edge(name(x, y + 1), name(x, y), 1.0)
    return g


class TestDiGraph(unittest.TestCase):
    def test_add_node_contains_len(self):
        g = DiGraph()
        self.assertEqual(len(g), 0)
        g.add_node("a")
        g.add_node("a")  # idempotent
        g.add_node("b")
        self.assertEqual(len(g), 2)
        self.assertIn("a", g)
        self.assertNotIn("z", g)

    def test_add_edge_auto_adds_and_defaults(self):
        g = DiGraph()
        g.add_edge("a", "b")
        self.assertIn("a", g)
        self.assertIn("b", g)
        self.assertEqual(len(g), 2)
        self.assertEqual(g.neighbors("a"), [("b", 1.0)])
        self.assertEqual(g.neighbors("b"), [])

    def test_nodes_and_neighbors_sorted(self):
        g = DiGraph()
        for v in ["c", "a", "d", "b"]:
            g.add_edge("m", v, 1.0)
        self.assertEqual(g.nodes(), ["a", "b", "c", "d", "m"])
        self.assertEqual([v for v, _w in g.neighbors("m")], ["a", "b", "c", "d"])

    def test_out_edges(self):
        g = DiGraph()
        g.add_edge("b", "c", 2.0)
        g.add_edge("a", "c", 3.0)
        g.add_edge("a", "b", 1.0)
        self.assertEqual(g.out_edges("a"), [("b", 1.0), ("c", 3.0)])
        self.assertEqual(
            g.out_edges(), [("a", "b", 1.0), ("a", "c", 3.0), ("b", "c", 2.0)]
        )

    def test_tuple_nodes_sort_and_dijkstra(self):
        g = DiGraph()
        g.add_edge((1, 0), (0, 0), 2.0)
        g.add_edge((0, 0), (0, 1), 1.0)
        g.add_edge((1, 0), (0, 1), 5.0)
        self.assertEqual(g.nodes(), [(0, 0), (0, 1), (1, 0)])
        self.assertEqual([v for v, _w in g.neighbors((1, 0))], [(0, 0), (0, 1)])
        dist, prev = dijkstra(g, (1, 0))
        self.assertEqual(dist[(0, 1)], 3.0)
        self.assertEqual(prev[(0, 1)], (0, 0))
        d, path = shortest_path(g, (1, 0), (0, 1))
        self.assertEqual((d, path), (3.0, [(1, 0), (0, 0), (0, 1)]))

    def test_negative_weight_allowed_in_storage(self):
        g = DiGraph()
        g.add_edge("a", "b", -2.5)  # storage must not reject
        self.assertEqual(g.neighbors("a"), [("b", -2.5)])


class TestFindCycleAndTopo(unittest.TestCase):
    def test_find_cycle_none_on_dag(self):
        g = DiGraph()
        g.add_edge("a", "b")
        g.add_edge("b", "c")
        g.add_edge("a", "c")
        g.add_node("isolated")
        self.assertIsNone(find_cycle(g))

    def test_find_cycle_witness_valid(self):
        g = DiGraph()
        g.add_edge("a", "b")
        g.add_edge("b", "c")
        g.add_edge("c", "a")
        g.add_edge("c", "d")
        cycle = find_cycle(g)
        assert_valid_cycle(self, g, cycle)
        self.assertEqual(set(cycle), {"a", "b", "c"})

    def test_find_cycle_self_loop(self):
        g = DiGraph()
        g.add_edge("v", "v")
        self.assertEqual(find_cycle(g), ["v"])

    def test_find_cycle_empty_graph(self):
        self.assertIsNone(find_cycle(DiGraph()))

    def test_topo_respects_edges_and_deterministic_order(self):
        g = DiGraph()
        g.add_edge("a", "c")
        g.add_edge("b", "c")
        g.add_edge("c", "d")
        g.add_edge("a", "d")
        order = topological_sort(g)
        self.assertEqual(order, ["a", "b", "c", "d"])
        pos = {n: i for i, n in enumerate(order)}
        for u, v in edge_set(g):
            self.assertLess(pos[u], pos[v])

    def test_topo_smallest_ready_first(self):
        g = DiGraph()
        g.add_edge("b", "d")
        g.add_edge("a", "d")
        g.add_node("c")  # isolated: ready from the start, sorted among roots
        # Ready initially: a, b, c -> a, b, then c vs d (d unlocked by b): c < d.
        self.assertEqual(topological_sort(g), ["a", "b", "c", "d"])

    def test_topo_empty_and_single(self):
        self.assertEqual(topological_sort(DiGraph()), [])
        g = DiGraph()
        g.add_node("only")
        self.assertEqual(topological_sort(g), ["only"])

    def test_topo_raises_cycle_error_with_witness(self):
        g = DiGraph()
        g.add_edge("x", "y")
        g.add_edge("y", "z")
        g.add_edge("z", "x")
        with self.assertRaises(CycleError) as ctx:
            topological_sort(g)
        self.assertIsInstance(ctx.exception, ValueError)
        assert_valid_cycle(self, g, ctx.exception.cycle)

    def test_topo_raises_on_self_loop(self):
        g = DiGraph()
        g.add_edge("v", "v")
        with self.assertRaises(CycleError) as ctx:
            topological_sort(g)
        self.assertEqual(ctx.exception.cycle, ["v"])


class TestSCCAndCondensation(unittest.TestCase):
    def two_cycles_with_bridge(self):
        g = DiGraph()
        g.add_edge("a", "b")
        g.add_edge("b", "c")
        g.add_edge("c", "a")   # cycle 1
        g.add_edge("c", "d")   # bridge
        g.add_edge("d", "e")
        g.add_edge("e", "d")   # cycle 2
        g.add_node("f")        # isolated
        return g

    def test_scc_known_partition(self):
        g = self.two_cycles_with_bridge()
        self.assertEqual(
            strongly_connected_components(g),
            [["a", "b", "c"], ["d", "e"], ["f"]],
        )

    def test_scc_dag_all_singletons(self):
        g = DiGraph()
        g.add_edge("b", "a")
        g.add_edge("a", "c")
        self.assertEqual(strongly_connected_components(g), [["a"], ["b"], ["c"]])

    def test_scc_empty(self):
        self.assertEqual(strongly_connected_components(DiGraph()), [])

    def test_condensation_is_dag_with_expected_shape(self):
        g = self.two_cycles_with_bridge()
        dag = condensation(g)
        self.assertEqual(len(dag), 3)                      # node count == #SCCs
        self.assertEqual(dag.nodes(), [0, 1, 2])
        self.assertIsNone(find_cycle(dag))                 # condensation is a DAG
        order = topological_sort(dag)                      # must not raise
        self.assertEqual(order, [0, 1, 2])                 # smallest-ready-first
        self.assertEqual(edge_set(dag), {(0, 1)})          # only the bridge survives
        self.assertEqual(dag.neighbors(0), [(1, 1.0)])

    def test_condensation_of_dag_preserves_edges(self):
        g = DiGraph()
        g.add_edge("a", "c")
        g.add_edge("b", "c")
        dag = condensation(g)
        self.assertEqual(len(dag), 3)
        self.assertIsNone(find_cycle(dag))
        self.assertEqual(edge_set(dag), {(0, 2), (1, 2)})

    def test_condensation_empty(self):
        dag = condensation(DiGraph())
        self.assertEqual(len(dag), 0)
        self.assertEqual(dag.nodes(), [])


class TestDijkstra(unittest.TestCase):
    def hand_graph(self):
        g = DiGraph()
        g.add_edge("s", "a", 1.0)
        g.add_edge("s", "b", 4.0)
        g.add_edge("a", "b", 1.0)
        g.add_edge("a", "c", 5.0)
        g.add_edge("b", "c", 1.0)
        g.add_node("z")  # unreachable
        return g

    def test_hand_computed_dist_and_prev(self):
        g = self.hand_graph()
        dist, prev = dijkstra(g, "s")
        self.assertEqual(dist["s"], 0.0)
        self.assertEqual(dist["a"], 1.0)
        self.assertEqual(dist["b"], 2.0)   # via a, not the direct 4.0 edge
        self.assertEqual(dist["c"], 3.0)   # via b
        self.assertEqual(dist["z"], float("inf"))
        self.assertEqual(set(dist), {"s", "a", "b", "c", "z"})
        self.assertIsNone(prev["s"])
        self.assertEqual(prev["a"], "s")
        self.assertEqual(prev["b"], "a")
        self.assertEqual(prev["c"], "b")
        self.assertNotIn("z", prev)        # prev covers reached nodes only

    def test_shortest_path_hand_computed(self):
        g = self.hand_graph()
        d, path = shortest_path(g, "s", "c")
        self.assertEqual(d, 3.0)
        self.assertEqual(path, ["s", "a", "b", "c"])
        self.assertEqual(assert_valid_path(self, g, path, "s", "c"), 3.0)

    def test_unreachable_returns_inf_empty(self):
        g = self.hand_graph()
        self.assertEqual(shortest_path(g, "s", "z"), (float("inf"), []))
        self.assertEqual(shortest_path(g, "z", "s"), (float("inf"), []))

    def test_same_source_target(self):
        g = self.hand_graph()
        self.assertEqual(shortest_path(g, "a", "a"), (0.0, ["a"]))

    def test_missing_source_valueerror(self):
        g = self.hand_graph()
        with self.assertRaises(ValueError):
            dijkstra(g, "nope")
        with self.assertRaises(ValueError):
            shortest_path(g, "nope", "a")

    def test_missing_target_valueerror(self):
        g = self.hand_graph()
        with self.assertRaises(ValueError):
            shortest_path(g, "s", "nope")

    def test_negative_weight_valueerror(self):
        g = DiGraph()
        g.add_edge("a", "b", 1.0)
        g.add_edge("b", "c", -1.0)
        with self.assertRaises(ValueError):
            dijkstra(g, "a")
        with self.assertRaises(ValueError):
            shortest_path(g, "a", "c")

    def test_negative_weight_anywhere_even_unreachable(self):
        g = DiGraph()
        g.add_edge("a", "b", 1.0)
        g.add_edge("x", "y", -3.0)  # separate component: still rejected
        with self.assertRaises(ValueError):
            dijkstra(g, "a")

    def test_validation_before_same_node_shortcut(self):
        g = DiGraph()
        g.add_edge("a", "b", -1.0)
        with self.assertRaises(ValueError):
            shortest_path(g, "a", "a")  # negative weight still rejected


class TestAStar(unittest.TestCase):
    def test_grid_astar_matches_dijkstra(self):
        g = grid_graph(3)

        def manhattan(node):
            x, y = (int(p) for p in node.split(","))
            tx, ty = 2, 2
            return float(abs(x - tx) + abs(y - ty))

        d_astar, path = astar(g, "0,0", "2,2", manhattan)
        d_dij, _prev = dijkstra(g, "0,0")
        self.assertEqual(d_astar, 4.0)          # Manhattan distance on 3x3 grid
        self.assertEqual(d_astar, d_dij["2,2"])
        self.assertEqual(assert_valid_path(self, g, path, "0,0", "2,2"), d_astar)

    def test_astar_zero_heuristic_equals_dijkstra(self):
        g = grid_graph(4)
        d_astar, path = astar(g, "0,0", "3,3", lambda _n: 0.0)
        d_dij, _p = dijkstra(g, "0,0")
        self.assertEqual(d_astar, d_dij["3,3"])
        self.assertEqual(assert_valid_path(self, g, path, "0,0", "3,3"), d_astar)

    def test_astar_unreachable_and_same_node(self):
        g = DiGraph()
        g.add_edge("a", "b", 1.0)
        g.add_node("z")
        h = lambda _n: 0.0
        self.assertEqual(astar(g, "a", "z", h), (float("inf"), []))
        self.assertEqual(astar(g, "a", "a", h), (0.0, ["a"]))

    def test_astar_errors(self):
        g = DiGraph()
        g.add_edge("a", "b", -1.0)
        h = lambda _n: 0.0
        with self.assertRaises(ValueError):
            astar(g, "a", "b", h)        # negative weight
        with self.assertRaises(ValueError):
            astar(g, "nope", "b", h)     # missing source
        with self.assertRaises(ValueError):
            astar(g, "a", "nope", h)     # missing target

    def test_astar_admissible_weighted_graph(self):
        g = DiGraph()
        g.add_edge("s", "a", 1.0)
        g.add_edge("s", "b", 4.0)
        g.add_edge("a", "b", 1.0)
        g.add_edge("a", "c", 5.0)
        g.add_edge("b", "c", 1.0)
        hmap = {"s": 3.0, "a": 2.0, "b": 1.0, "c": 0.0}
        d, path = astar(g, "s", "c", lambda n: hmap[n])
        self.assertEqual(d, 3.0)
        self.assertEqual(path, ["s", "a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
