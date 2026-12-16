# Lesson 20-04: Skills, MCP Tools & Reusable Agent Customizations

**Track:** `20-agentic-coding` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisites:** 20-02, 20-03

> Reference: self-contained customization, MCP registry, and hook pipeline module
> using Python 3.9+ stdlib only. Patterns apply across coding agents (Claude
> Code, Cursor, Codex, Antigravity).

---

## 1. Why This Matters

Modern coding agents fail rapidly when every workflow instruction, style rule,
and external tool JSON schema is stuffed eagerly into the initial system prompt.
If a workspace installs 40 skills and 8 Model Context Protocol (MCP) servers
(GitHub, Postgres, Supabase, Chrome DevTools, Stitch), eager injection burns
30,000+ context tokens before the user types a single word. Worse, irrelevant
instructions dilute attention ("lost-in-the-middle"), and unguarded tool calls
let an agent run destructive SQL or leak credentials from tool outputs.

Production agent harnesses — including **Antigravity** (`SKILL.md` discovery,
lazy MCP tool schemas, and customization layering), Claude Code hooks, and
Cursor rules — solve this with three composable primitives:

1. **Progressive disclosure for skills:** Index only tiny frontmatter metadata
   (`name`, `description`, `triggers`) up front; load full markdown bodies only
   when a task matches and activates a skill.
2. **Scope precedence layering:** Resolve conflicting customizations deterministically
   (`builtin < plugin < user < workspace`) so repo-local rules cleanly override
   shared defaults without editing upstream plugins.
3. **Lazy MCP discovery + pre/post guardrail hooks:** Index compact
   `(server, tool_name)` summaries, enforce server allowlists and schema loading
   before execution, and gate every call through an ordered `pre_tool` /
   `post_tool` hook pipeline (`ALLOW`, `MODIFY_ARGS`, `BLOCK`) with a complete
   audit trail.

---

## 2. Core Mental Model

### 2.1 Progressive Disclosure & Hook Pipeline Architecture

```text
  SKILL.md files (builtin < plugin < user < workspace)
     |
     v  parse_skill_markdown() -> SkillMeta (~30 tokens) + body (lazy)
  SkillRegistry
     |-- render_catalog() ----> tiny metadata catalog in system prompt
     |-- match_skills(task) --> ranked SkillMeta matches
     '-- activate_skill() ----> loads full SkillDocument.body on demand

  HookPipeline.execute(registry, server, tool, args)
     |
     +--> [pre_tool hooks sorted by (priority, name)]
     |       |-- ALLOW --------> continue
     |       |-- MODIFY_ARGS --> update args & continue
     |       '-- BLOCK --------> short-circuit (tool NOT called!)
     v
  McpRegistry.call_mcp_tool()
     |-- allowlist check ------> McpAccessDeniedError
     |-- schema loaded check --> McpSchemaNotLoadedError (unless auto_discover)
     |-- validate args --------> McpValidationError
     v
  [post_tool hooks sorted by (priority, name)] -> PipelineResult + audit_trail
```

### 2.2 Eager Loading vs. Progressive Disclosure

| Dimension | Eager Injection | Progressive Disclosure (This Lesson) |
|---|---|---|
| Initial prompt size | All skill bodies + all MCP JSON schemas | Only `SkillMeta` catalog + `(server, name)` index |
| Override conflicts | Undefined or prompt-order dependent | Deterministic `builtin < plugin < user < workspace` |
| Unloaded MCP calls | Hallucinated args sent straight to handler | Blocked via `McpSchemaNotLoadedError` until discovered |
| Policy enforcement | Ad-hoc prompt warnings ("please don't...") | Deterministic `pre_tool` / `post_tool` hook short-circuit |

### 2.3 Worked Example: Trace Through Discovery, Override & Guardrail Block

Suppose a repo registers two skills named `db-migrate`: one at `Scope.PLUGIN`
(`body_tokens=400`) and one at `Scope.WORKSPACE` (`body_tokens=300`). `SkillRegistry`
resolves `Scope.WORKSPACE` as active and increments `shadowed_count("db-migrate") = 1`.
Along with two unrelated skills (`400` body tokens each), `eager_tokens` would
include all `300 + 400 + 400 = 1100` body tokens plus catalog overhead. Activating
only `db-migrate` loads just `300` body tokens — saving `800` tokens.

Next, `McpRegistry(allowed_servers={"supabase"})` indexes `("supabase", "execute_sql")`.
Calling `call_mcp_tool("supabase", "execute_sql", {"sql": "SELECT 1"})` before
`discover_tool` or `auto_discover=True` raises `McpSchemaNotLoadedError`. Once
discovered, `HookPipeline` runs `pre_tool` hook `inject-limit` (priority `10`,
returns `MODIFY_ARGS` adding `limit=100`) followed by `block-ddl` (priority `20`).
For `"DROP TABLE users"`, `block-ddl` returns `BLOCK`, short-circuiting execution
with `allowed=False`, `blocked_by="block-ddl"`, `result=None`, and a two-entry
`audit_trail`.

### 2.4 Complexity & Design Trade-offs

- **Token vs. latency trade-off:** Progressive disclosure slashes base prompt
  tokens ($O(|S_{\text{active}}|)$ metadata vs. $O(\sum |B_i|)$ bodies) at the
  cost of one extra activation or `discover_tool` round trip when a tool or
  skill is first needed.
- **Deterministic hooks vs. LLM self-policing:** Prompting an agent *"never run
  DROP TABLE"* is probabilistic; deterministic `pre_tool` hooks enforce hard
  invariants outside model weights, analogous to kernel system-call filters.

### 2.5 Failure Modes & Edge Cases

- **Malformed frontmatter:** Missing opening/closing `---` lines, non-key-value
  lines inside frontmatter, or empty `name`/`description` must raise `ValueError`.
- **Same-scope collisions:** Registering two skills with the same `name` in the
  same `Scope` is ambiguous and must raise `ValueError`; lower-scope registration
  after a higher-scope registration returns `False` without overwriting.
- **Python `bool` / `int` trap:** In Python, `isinstance(True, int)` is `True`.
  MCP argument validation must explicitly reject `bool` for `"integer"` and
  `"number"`, and reject `NaN`/`inf` floats for `"number"`.
- **Allowlist before loader:** `discover_tool` and `call_mcp_tool` must verify
  `allowed_servers` *before* invoking `schema_loader` so untrusted servers never
  execute loader callbacks (`McpAccessDeniedError`).
- **Invalid hook outcomes:** `MODIFY_ARGS` with `modified_args=None` in `PRE_TOOL`,
  or `MODIFY_ARGS` in `POST_TOOL`, or duplicate hook names in the same stage,
  must raise `ValueError`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 20-04
```

Open `work/20-04/customization_engine.py`. Enums (`Scope`, `HookStage`,
`HookDecisionKind`), `SCOPE_PRIORITY`, exceptions (`McpAccessDeniedError`,
`McpSchemaNotLoadedError`, `McpValidationError`), `estimate_tokens(text)`
(`(len(text) + 3) // 4 if text else 0`), and all frozen dataclasses (`SkillMeta`,
`SkillDocument`, `TokenBudgetReport`, `McpToolSummary`, `McpToolSchema`,
`HookOutcome`, `HookContext`, `HookSpec`, `AuditEntry`, `PipelineResult`) are
provided. Implement:

1. **`parse_skill_markdown(text, *, scope, source_path="<memory>") -> SkillDocument`** —
   parse `---` YAML frontmatter (`name`, `description`, inline or `- item`
   `triggers`), trim body, compute `body_tokens`, and validate required fields.
2. **`SkillRegistry`** — `register` (scope priority & same-scope `ValueError`),
   `active_skills`, `get_meta`, `shadowed_count`, `render_catalog` (metadata
   only, sorted by name), `match_skills` (`+3` trigger substring, `+1` shared
   word `>= 3` chars, sorted `(-score, -priority, name)`), `activate_skill`,
   `activated_names`, and `token_savings_report`.
3. **`McpRegistry`** — `register_summary` (no eager loader call),
   `attach_schema`, `list_index`, `loaded_tools`, `discover_tool` (cached,
   verifies `(server, name)` match), and `call_mcp_tool` (allowlist, schema
   loaded guard, strict type/required/unknown-key validation).
4. **`HookPipeline`** — `add_hook` and `execute` running `pre_tool` hooks in
   `(priority, name)` order (`ALLOW`, `MODIFY_ARGS`, `BLOCK` short-circuit),
   invoking `registry.call_mcp_tool`, and running `post_tool` hooks (`ALLOW`,
   `BLOCK` short-circuit) while building `audit_trail`.

Run the automated test suite:

```bash
./learn test 20-04
./learn test 20-04 --solution
```

---

## 4. Further Reading

- [Out of the Tar Pit](../../../papers/out-of-the-tar-pit.md) — why separating
  essential state/contracts from accidental prompt complexity keeps systems maintainable.
- [Reflections on Trusting Trust](../../../papers/trusting-trust.md) — supply-chain
  trust boundaries when loading external plugins and schemas.
- [Debugging Playbook](../../../guides/debugging-playbook.md) — isolating
  deterministic failures via structured audit logs and reproduction harnesses.
- Model Context Protocol (MCP) Specification — client/server capability
  negotiation, tool discovery, and schema validation.
