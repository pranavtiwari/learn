"""Tests for lesson 02-04: content-addressed incremental build runner."""

from __future__ import annotations

import hashlib
import unittest

from buildrunner import (
    BuildRunner,
    ContentAddressableStore,
    HermeticError,
    Target,
    cache_key,
    default_executor,
    validate_outputs,
)


class CountingExecutor:
    """Fake tool that records every invocation and delegates to default."""

    def __init__(self) -> None:
        self.calls: list[tuple[tuple[str, ...], str, dict[str, bytes]]] = []

    def __call__(
        self, command, inputs, output_name
    ) -> bytes:
        self.calls.append((command, output_name, dict(inputs)))
        return default_executor(command, inputs, output_name)

    def commands(self) -> list[tuple[str, ...]]:
        return [c for c, _, _ in self.calls]


def diamond(base_src: bytes = b"base v1") -> dict[str, Target]:
    return {
        "base": Target(
            name="base",
            sources={"base.c": base_src},
            command=("compile", "base.c"),
            outputs=("base.o",),
        ),
        "lib1": Target(
            name="lib1",
            sources={"lib1.c": b"lib1 v1"},
            deps=("base",),
            command=("compile", "lib1.c"),
            outputs=("lib1.o",),
        ),
        "lib2": Target(
            name="lib2",
            sources={"lib2.c": b"lib2 v1"},
            deps=("base",),
            command=("compile", "lib2.c"),
            outputs=("lib2.o",),
        ),
        "app": Target(
            name="app",
            sources={"main.c": b"main v1"},
            deps=("lib1", "lib2"),
            command=("link", "main.c"),
            outputs=("app.bin",),
        ),
        "solo": Target(
            name="solo",
            sources={"solo.c": b"solo v1"},
            command=("compile", "solo.c"),
            outputs=("solo.o",),
        ),
    }


class TestTargetValidation(unittest.TestCase):
    def test_empty_name_rejected(self):
        with self.assertRaises(ValueError):
            Target(name="", sources={}, outputs=("x.o",))

    def test_empty_outputs_rejected(self):
        with self.assertRaises(ValueError):
            Target(name="x", sources={}, outputs=())


class TestContentAddressableStore(unittest.TestCase):
    def test_put_returns_sha256_digest_and_get_roundtrips(self):
        store = ContentAddressableStore()
        digest = store.put(b"hello")
        self.assertEqual(digest, hashlib.sha256(b"hello").hexdigest())
        self.assertEqual(store.get(digest), b"hello")

    def test_contains_and_len_and_dedup(self):
        store = ContentAddressableStore()
        d1 = store.put(b"a")
        store.put(b"a")  # same content -> same digest, no growth
        store.put(b"b")
        self.assertIn(d1, store)
        self.assertNotIn("0" * 64, store)
        self.assertEqual(len(store), 2)

    def test_get_missing_raises_key_error(self):
        with self.assertRaises(KeyError):
            ContentAddressableStore().get("f" * 64)


class TestCacheKey(unittest.TestCase):
    def setUp(self):
        self.target = Target(
            name="lib",
            sources={"a.c": b"AAA", "b.c": b"BBB"},
            deps=("base",),
            command=("compile", "a.c"),
            outputs=("lib.o",),
        )
        self.dep_keys = {"base": "0" * 64}

    def test_stable_for_equal_inputs(self):
        again = Target(
            name="lib",
            sources={"b.c": b"BBB", "a.c": b"AAA"},  # order differs
            deps=("base",),
            command=("compile", "a.c"),
            outputs=("lib.o",),
        )
        self.assertEqual(
            cache_key(self.target, self.dep_keys),
            cache_key(again, self.dep_keys),
        )

    def test_changes_with_source_content(self):
        changed = Target(
            name="lib",
            sources={"a.c": b"CHANGED", "b.c": b"BBB"},
            deps=("base",),
            command=("compile", "a.c"),
            outputs=("lib.o",),
        )
        self.assertNotEqual(
            cache_key(self.target, self.dep_keys),
            cache_key(changed, self.dep_keys),
        )

    def test_changes_with_command_and_toolchain(self):
        other_cmd = Target(
            name="lib",
            sources={"a.c": b"AAA"},
            deps=("base",),
            command=("compile", "-O2", "a.c"),
            outputs=("lib.o",),
        )
        key = cache_key(self.target, self.dep_keys)
        self.assertNotEqual(key, cache_key(other_cmd, self.dep_keys))
        self.assertNotEqual(
            key, cache_key(self.target, self.dep_keys, toolchain="gcc 13")
        )

    def test_propagates_dep_key_changes(self):
        self.assertNotEqual(
            cache_key(self.target, {"base": "0" * 64}),
            cache_key(self.target, {"base": "1" * 64}),
        )

    def test_missing_dep_key_raises_key_error(self):
        with self.assertRaises(KeyError):
            cache_key(self.target, {})


class TestDefaultExecutor(unittest.TestCase):
    def test_deterministic_and_sensitive_to_all_inputs(self):
        a = default_executor(("cc", "x.c"), {"x.c": b"1"}, "x.o")
        b = default_executor(("cc", "x.c"), {"x.c": b"1"}, "x.o")
        self.assertEqual(a, b)
        self.assertNotEqual(
            a, default_executor(("cc", "x.c"), {"x.c": b"1"}, "y.o")
        )
        self.assertNotEqual(
            a, default_executor(("cc", "x.c"), {"x.c": b"2"}, "x.o")
        )
        self.assertNotEqual(
            a, default_executor(("ld", "x.c"), {"x.c": b"1"}, "x.o")
        )


class TestValidateOutputs(unittest.TestCase):
    def setUp(self):
        self.target = Target(
            name="t", sources={}, outputs=("a.o", "b.o")
        )

    def test_exact_set_passes(self):
        validate_outputs(self.target, {"a.o", "b.o"})  # no raise

    def test_extra_output_is_hermetic_error(self):
        with self.assertRaises(HermeticError):
            validate_outputs(self.target, {"a.o", "b.o", "sneaky.txt"})

    def test_missing_output_is_hermetic_error(self):
        with self.assertRaises(HermeticError):
            validate_outputs(self.target, {"a.o"})

    def test_hermetic_error_is_exception(self):
        self.assertTrue(issubclass(HermeticError, Exception))


class TestBuildRunner(unittest.TestCase):
    def setUp(self):
        self.executor = CountingExecutor()
        self.runner = BuildRunner(executor=self.executor)

    def test_first_build_executes_diamond_deps_first(self):
        result = self.runner.build(diamond(), ["app"])
        # Kahn + sorted tie-break: base, then lib1/lib2, then app.
        self.assertEqual(result.executed, ("base", "lib1", "lib2", "app"))
        self.assertEqual(result.cached, ())
        self.assertEqual(set(result.outputs), {"base", "lib1", "lib2", "app"})
        self.assertEqual(set(result.outputs["app"]), {"app.bin"})
        self.assertEqual(len(self.executor.calls), 4)

    def test_second_identical_build_is_fully_cached(self):
        first = self.runner.build(diamond(), ["app"])
        calls_after_first = len(self.executor.calls)
        second = self.runner.build(diamond(), ["app"])
        self.assertEqual(second.executed, ())
        self.assertEqual(second.cached, first.executed)
        self.assertEqual(second.outputs, first.outputs)
        self.assertEqual(len(self.executor.calls), calls_after_first)

    def test_leaf_change_reexecutes_dependents_only(self):
        self.runner.build(diamond(), ["app", "solo"])
        self.executor.calls.clear()
        result = self.runner.build(diamond(base_src=b"base v2"), ["app", "solo"])
        self.assertEqual(result.executed, ("base", "lib1", "lib2", "app"))
        self.assertEqual(result.cached, ("solo",))
        # Solo's command never ran again.
        self.assertNotIn(("compile", "solo.c"), self.executor.commands())

    def test_goal_subset_does_not_build_unrelated(self):
        result = self.runner.build(diamond(), ["lib1"])
        self.assertEqual(set(result.outputs), {"base", "lib1"})
        self.assertEqual(result.executed, ("base", "lib1"))
        self.assertNotIn(("compile", "lib2.c"), self.executor.commands())

    def test_unknown_goal_raises_key_error(self):
        with self.assertRaises(KeyError):
            self.runner.build(diamond(), ["ghost"])

    def test_unknown_dep_raises_key_error(self):
        targets = diamond()
        targets["bad"] = Target(
            name="bad",
            sources={},
            deps=("ghost",),
            outputs=("bad.o",),
        )
        with self.assertRaises(KeyError):
            self.runner.build(targets, ["bad"])

    def test_cycle_raises_value_error(self):
        targets = {
            "a": Target(name="a", sources={}, deps=("b",), outputs=("a.o",)),
            "b": Target(name="b", sources={}, deps=("a",), outputs=("b.o",)),
        }
        with self.assertRaises(ValueError):
            self.runner.build(targets, ["a"])

    def test_effective_inputs_include_dep_outputs(self):
        result = self.runner.build(diamond(), ["app"])
        app_inputs = {
            out: inputs
            for cmd, out, inputs in self.executor.calls
            if cmd == ("link", "main.c")
        }["app.bin"]
        # Dep outputs are visible under their output names...
        self.assertEqual(app_inputs["lib1.o"], result.outputs["lib1"]["lib1.o"])
        self.assertEqual(app_inputs["lib2.o"], result.outputs["lib2"]["lib2.o"])
        # ...and the target's own sources ride along.
        self.assertEqual(app_inputs["main.c"], b"main v1")

    def test_own_sources_override_dep_outputs_on_conflict(self):
        targets = {
            "base": Target(
                name="base",
                sources={"in.txt": b"base version"},
                command=("gen",),
                outputs=("shared",),
            ),
            "top": Target(
                name="top",
                sources={"shared": b"my version"},
                deps=("base",),
                command=("use",),
                outputs=("top.o",),
            ),
        }
        self.runner.build(targets, ["top"])
        top_inputs = {
            out: inputs
            for cmd, out, inputs in self.executor.calls
            if cmd == ("use",)
        }["top.o"]
        self.assertEqual(top_inputs["shared"], b"my version")

    def test_new_runner_sharing_store_hits_cache(self):
        store = ContentAddressableStore()
        BuildRunner(store=store, executor=self.executor).build(diamond(), ["app"])
        calls = len(self.executor.calls)
        result = BuildRunner(store=store, executor=self.executor).build(
            diamond(), ["app"]
        )
        self.assertEqual(result.executed, ())
        self.assertEqual(result.cached, ("base", "lib1", "lib2", "app"))
        self.assertEqual(len(self.executor.calls), calls)

    def test_toolchain_change_invalidates_cache(self):
        store = ContentAddressableStore()
        r1 = BuildRunner(store=store, executor=self.executor)
        r1.build(diamond(), ["app"])
        r2 = BuildRunner(
            store=store, executor=self.executor, toolchain="mini-build 2.0"
        )
        result = r2.build(diamond(), ["app"])
        self.assertEqual(result.executed, ("base", "lib1", "lib2", "app"))
        self.assertEqual(result.cached, ())


if __name__ == "__main__":
    unittest.main()
