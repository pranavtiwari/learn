# Hints for 20-04: Skills, MCP Tools & Reusable Agent Customizations

## Level 1 — Separate Metadata Indexing from Full-Body Loading

Both `SkillRegistry` and `McpRegistry` use two-phase **progressive disclosure**. At startup, `SkillRegistry.render_catalog()` and `McpRegistry.list_index()` only expose compact names, triggers, and 1-line summaries. Keep full `SkillDocument.body` text and `McpToolSchema` definitions in internal dictionaries so they are only pulled into context when `activate_skill()` or `discover_tool()` is explicitly called.

## Level 2 — Enforcing Scope Priority, Lazy Schemas & Hook Ordering

- In `SkillRegistry.register`, compare `SCOPE_PRIORITY[skill.meta.scope]` against the existing skill's priority: equal priority raises `ValueError`, strictly higher replaces the active skill while incrementing `_shadowed[name]`, and strictly lower keeps the existing skill while still incrementing `_shadowed[name]`.
- In `McpRegistry.call_mcp_tool`, always enforce `allowed_servers` *before* touching loaders or schemas (`McpAccessDeniedError`). If the schema is not in `_schemas` and `auto_discover=False`, raise `McpSchemaNotLoadedError`. Reject `bool` values when validating `"integer"` and `"number"` (since `isinstance(True, int)` is `True` in Python!).
- In `HookPipeline.execute`, sort hooks by `(hook.priority, hook.name)` and pass `dict(current_args)` so hooks cannot silently mutate caller dictionaries out-of-band.

## Level 3 — Matching Tie-Breakers & Hook Short-Circuiting

```python
# Skill matching score & deterministic sort key
score = sum(3 for t in meta.triggers if t.lower() in prompt_lower)
score += len(prompt_words & _word_tokens(f"{meta.name} {meta.description}"))
# Sort by (-score, -SCOPE_PRIORITY[meta.scope], meta.name)
```

Watch out for three subtle pitfalls:
1. `HookOutcome` with `HookDecisionKind.MODIFY_ARGS` requires `modified_args is not None` in `PRE_TOOL`, and is invalid (`ValueError`) in `POST_TOOL`.
2. When any `PRE_TOOL` hook returns `BLOCK`, return immediately with `allowed=False`, `blocked_by=hook.name`, and the partial `audit_trail` recorded up to that hook — never invoke `registry.call_mcp_tool` or `POST_TOOL` hooks.
3. In `token_savings_report`, deduplicate `activated` names before summing `body_tokens` so activating the same skill twice never double-counts its body tokens.
