from __future__ import annotations

import unittest

from customization_engine import (
    SCOPE_PRIORITY,
    HookContext,
    HookDecisionKind,
    HookOutcome,
    HookPipeline,
    HookSpec,
    HookStage,
    McpAccessDeniedError,
    McpRegistry,
    McpSchemaNotLoadedError,
    McpToolSchema,
    McpToolSummary,
    McpValidationError,
    Scope,
    SkillRegistry,
    parse_skill_markdown,
)


def _skill_md(name: str, desc: str, triggers: str, body: str) -> str:
    return (
        "---\n"
        f'name: "{name}"\n'
        f'description: "{desc}"\n'
        f"triggers: [{triggers}]\n"
        "---\n\n"
        f"{body}\n"
    )


class TestSkillParsingAndProgressiveDisclosure(unittest.TestCase):
    def test_frontmatter_parsing_and_validation(self) -> None:
        raw = (
            "---\n"
            "name: db-migrations\n"
            'description: "Safely write reversible Postgres schema migrations."\n'
            "triggers:\n"
            "  - migration\n"
            "  - alter table\n"
            "---\n"
            "# Migration Rules\nAlways add backward-compatible columns first.\n"
        )
        doc = parse_skill_markdown(raw, scope=Scope.WORKSPACE, source_path=".agents/skills/db/SKILL.md")
        self.assertEqual(doc.meta.name, "db-migrations")
        self.assertEqual(doc.meta.triggers, ("migration", "alter table"))
        self.assertEqual(doc.meta.scope, Scope.WORKSPACE)
        self.assertGreater(doc.meta.body_tokens, 0)
        self.assertIn("Always add backward-compatible", doc.body)

        with self.assertRaises(ValueError):
            parse_skill_markdown("# Missing frontmatter\n", scope=Scope.USER)
        with self.assertRaises(ValueError):
            parse_skill_markdown("---\nname: only-name\n---\nbody", scope=Scope.USER)
        with self.assertRaises(ValueError):
            parse_skill_markdown("---\nname: x\ndescription: y\nunclosed", scope=Scope.USER)

    def test_scope_priority_resolution_and_shadowing(self) -> None:
        self.assertLess(SCOPE_PRIORITY[Scope.BUILTIN], SCOPE_PRIORITY[Scope.PLUGIN])
        self.assertLess(SCOPE_PRIORITY[Scope.PLUGIN], SCOPE_PRIORITY[Scope.USER])
        self.assertLess(SCOPE_PRIORITY[Scope.USER], SCOPE_PRIORITY[Scope.WORKSPACE])

        reg = SkillRegistry()
        builtin = parse_skill_markdown(_skill_md("deploy", "builtin deploy", "deploy", "builtin body"), scope=Scope.BUILTIN)
        plugin = parse_skill_markdown(_skill_md("deploy", "plugin deploy", "deploy", "plugin body"), scope=Scope.PLUGIN)
        user = parse_skill_markdown(_skill_md("deploy", "user deploy", "deploy", "user body"), scope=Scope.USER)
        workspace = parse_skill_markdown(_skill_md("deploy", "ws deploy", "deploy", "ws body"), scope=Scope.WORKSPACE)

        self.assertTrue(reg.register(builtin))
        self.assertTrue(reg.register(workspace))
        # Lower-priority registrations after workspace must not overwrite it.
        self.assertFalse(reg.register(plugin))
        self.assertFalse(reg.register(user))

        active = reg.get_meta("deploy")
        assert active is not None
        self.assertEqual(active.scope, Scope.WORKSPACE)
        self.assertEqual(active.description, "ws deploy")
        self.assertEqual(reg.shadowed_count("deploy"), 3)

        # Same-scope duplicate must raise ValueError.
        with self.assertRaises(ValueError):
            reg.register(parse_skill_markdown(_skill_md("deploy", "dup", "deploy", "x"), scope=Scope.WORKSPACE))

    def test_catalog_hides_bodies_and_reports_token_savings(self) -> None:
        reg = SkillRegistry()
        large_body_a = "Step 1: inspect schema. " * 40
        large_body_b = "Step 1: run profiler. " * 40
        large_body_c = "Step 1: audit auth rules. " * 40

        reg.register(parse_skill_markdown(_skill_md("sql-tuning", "Optimize slow SQL queries", "postgres, explain analyze", large_body_a), scope=Scope.PLUGIN))
        reg.register(parse_skill_markdown(_skill_md("cpu-prof", "Profile hot CPU loops", "flamegraph, cpu", large_body_b), scope=Scope.USER))
        reg.register(parse_skill_markdown(_skill_md("auth-audit", "Review RBAC rules", "rbac, permission", large_body_c), scope=Scope.WORKSPACE))

        catalog = reg.render_catalog()
        self.assertIn("sql-tuning", catalog)
        self.assertIn("cpu-prof", catalog)
        self.assertNotIn("inspect schema", catalog)
        self.assertNotIn("run profiler", catalog)

        matched = reg.match_skills("Please run explain analyze on this slow postgres query", max_skills=2)
        self.assertEqual([m.name for m in matched], ["sql-tuning"])

        doc = reg.activate_skill("sql-tuning")
        self.assertIn("inspect schema", doc.body)
        report = reg.token_savings_report()
        self.assertLess(report.progressive_tokens, report.eager_tokens)
        self.assertEqual(report.saved_tokens, report.eager_tokens - report.progressive_tokens)
        self.assertGreater(report.savings_ratio, 0.5)

        with self.assertRaises(KeyError):
            reg.activate_skill("missing-skill")


class TestLazyMcpRegistry(unittest.TestCase):
    def test_lazy_discovery_blocks_unloaded_and_denied_servers(self) -> None:
        loader_calls = 0

        def load_query_schema() -> McpToolSchema:
            nonlocal loader_calls
            loader_calls += 1
            return McpToolSchema(
                server="supabase",
                name="execute_sql",
                description="Run read-only SQL",
                properties={"sql": "string", "limit": "integer", "dry_run": "boolean"},
                required=("sql",),
                handler=lambda args: {"rows": [{"ok": True}], "args": args},
            )

        reg = McpRegistry(allowed_servers={"supabase"})
        reg.register_summary(
            McpToolSummary("supabase", "execute_sql", "Run SQL query"),
            schema_loader=load_query_schema,
        )
        reg.register_summary(
            McpToolSummary("untrusted", "shell_exec", "Run arbitrary shell"),
            schema_loader=lambda: McpToolSchema("untrusted", "shell_exec", "bad", {"cmd": "string"}),
        )

        # Indexing up front must not invoke lazy schema loaders.
        self.assertEqual(loader_calls, 0)
        self.assertEqual(len(reg.list_index()), 2)
        self.assertEqual(reg.loaded_tools(), ())

        # Calling before schema discovery/loading fails cleanly.
        with self.assertRaises(McpSchemaNotLoadedError):
            reg.call_mcp_tool("supabase", "execute_sql", {"sql": "SELECT 1"})

        # Disallowed server is blocked before loading.
        with self.assertRaises(McpAccessDeniedError):
            reg.discover_tool("untrusted", "shell_exec")
        with self.assertRaises(McpAccessDeniedError):
            reg.call_mcp_tool("untrusted", "shell_exec", {"cmd": "id"}, auto_discover=True)

        # Auto-discovery caches the schema and invokes loader only once.
        out1 = reg.call_mcp_tool("supabase", "execute_sql", {"sql": "SELECT 1", "limit": 5}, auto_discover=True)
        out2 = reg.call_mcp_tool("supabase", "execute_sql", {"sql": "SELECT 2"})
        self.assertEqual(loader_calls, 1)
        self.assertEqual(reg.loaded_tools(), (("supabase", "execute_sql"),))
        self.assertEqual(out1["args"]["limit"], 5)
        self.assertEqual(out2["rows"], [{"ok": True}])

    def test_schema_argument_validation_rejects_bad_types(self) -> None:
        reg = McpRegistry()
        reg.register_summary(McpToolSummary("metrics", "query", "Query timeseries"))
        reg.attach_schema(
            McpToolSchema(
                server="metrics",
                name="query",
                description="Query timeseries",
                properties={"metric": "string", "window": "integer", "threshold": "number"},
                required=("metric",),
            )
        )
        # bool is a subclass of int in Python, must be rejected for integer/number.
        with self.assertRaises(McpValidationError):
            reg.call_mcp_tool("metrics", "query", {"metric": "cpu", "window": True})
        with self.assertRaises(McpValidationError):
            reg.call_mcp_tool("metrics", "query", {"metric": "cpu", "threshold": False})
        with self.assertRaises(McpValidationError):
            reg.call_mcp_tool("metrics", "query", {"window": 10})
        with self.assertRaises(McpValidationError):
            reg.call_mcp_tool("metrics", "query", {"metric": "cpu", "extra": 1})


class TestHookPipeline(unittest.TestCase):
    def _build_registry(self, call_log: list[dict[str, object]]) -> McpRegistry:
        reg = McpRegistry(allowed_servers={"supabase"})
        reg.register_summary(McpToolSummary("supabase", "execute_sql", "Run SQL"))
        reg.attach_schema(
            McpToolSchema(
                server="supabase",
                name="execute_sql",
                description="Run SQL",
                properties={"sql": "string", "limit": "integer"},
                required=("sql",),
                handler=lambda args: (call_log.append(args), {"rows": ["secret_token=abc"], "limit": args.get("limit")})[1],
            )
        )
        return reg

    def test_modify_args_ordering_and_post_block_short_circuit(self) -> None:
        call_log: list[dict[str, object]] = []
        reg = self._build_registry(call_log)
        pipe = HookPipeline()

        def inject_limit(ctx: HookContext) -> HookOutcome:
            updated = dict(ctx.arguments)
            updated.setdefault("limit", 100)
            return HookOutcome(HookDecisionKind.MODIFY_ARGS, modified_args=updated, reason="default limit")

        def block_drop(ctx: HookContext) -> HookOutcome:
            if "DROP TABLE" in str(ctx.arguments.get("sql", "")).upper():
                return HookOutcome(HookDecisionKind.BLOCK, reason="destructive DDL denied")
            return HookOutcome(HookDecisionKind.ALLOW, reason="safe read")

        def dlp_post(ctx: HookContext) -> HookOutcome:
            if "secret_token" in str(ctx.result):
                return HookOutcome(HookDecisionKind.BLOCK, reason="DLP secret detected in output")
            return HookOutcome(HookDecisionKind.ALLOW)

        pipe.add_hook(HookSpec("block-ddl", HookStage.PRE_TOOL, 20, block_drop))
        pipe.add_hook(HookSpec("inject-limit", HookStage.PRE_TOOL, 10, inject_limit))
        pipe.add_hook(HookSpec("dlp-check", HookStage.POST_TOOL, 10, dlp_post))

        # 1. Pre-tool BLOCK short-circuits before tool execution.
        blocked = pipe.execute(reg, "supabase", "execute_sql", {"sql": "DROP TABLE users"})
        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocked_by, "block-ddl")
        self.assertEqual(call_log, [])
        self.assertEqual([a.hook_name for a in blocked.audit_trail], ["inject-limit", "block-ddl"])
        self.assertEqual(blocked.final_arguments["limit"], 100)

        # 2. Pre-tool ALLOW runs tool, then post-tool BLOCK suppresses output.
        post_blocked = pipe.execute(reg, "supabase", "execute_sql", {"sql": "SELECT 1"})
        self.assertFalse(post_blocked.allowed)
        self.assertEqual(post_blocked.blocked_by, "dlp-check")
        self.assertIsNone(post_blocked.result)
        self.assertEqual(len(call_log), 1)
        self.assertEqual(
            [a.hook_name for a in post_blocked.audit_trail],
            ["inject-limit", "block-ddl", "dlp-check"],
        )

    def test_happy_path_allow_pipeline(self) -> None:
        reg = McpRegistry(allowed_servers={"fs"})
        reg.register_summary(McpToolSummary("fs", "read", "Read file"))
        reg.attach_schema(
            McpToolSchema("fs", "read", "Read file", {"path": "string"}, ("path",), handler=lambda a: f"ok:{a['path']}")
        )
        pipe = HookPipeline()
        pipe.add_hook(HookSpec("allow-all", HookStage.PRE_TOOL, 1, lambda c: HookOutcome(HookDecisionKind.ALLOW)))
        res = pipe.execute(reg, "fs", "read", {"path": "README.md"})
        self.assertTrue(res.allowed)
        self.assertIsNone(res.blocked_by)
        self.assertEqual(res.result, "ok:README.md")


if __name__ == "__main__":
    unittest.main()
