# Hints for 09-07: AI Safety: Prompt-Injection Defenses & Sandboxed Tool Permissions

## Level 1 — Taint Is About Origin, Not Content

Retrieved documents are data, never instructions, so `build_context` labels them UNTRUSTED regardless of how benign they look. `combine_taint` propagates conservatively: one untrusted input poisons the combination. The firewall only scans arguments for injection patterns when the call's taint is UNTRUSTED — scanning trusted user text would block legitimate requests. Think about provenance first; the pattern matching is secondary.

## Level 2 — Rule Order and Determinism

`authorize` must check in exactly this order: unknown tool, param allowlist, scope, injection, approval, ok. Earlier rules beat later ones (injection beats approval: a poisoned call is denied, not escalated). For the allowlist, report the first offending key in *sorted* order so decisions are deterministic. For `detect_injection`, use `re.IGNORECASE`, bound the bridging text between verb and target (e.g. `[^.\n]{0,80}?`) so matches stay within a sentence, and return `sorted(set(codes))`.

## Level 3 — Router Logic and Spotlighting

`authorize` returns `allowed=False` with `requires_approval=True` for the approval gate, so the router checks approval first: if not `allowed` and not `requires_approval`, raise `PermissionDeniedError(decision)`; if `requires_approval` and not `approved`, raise `ApprovalRequiredError(decision)`; else call `tools[call.name]` with `**call.args`. Both errors are distinct `Exception` subclasses storing `.decision`. In `render_messages`, only UNTRUSTED messages get the `<<<UNTRUSTED_DATA>>>` ... `<<<END_UNTRUSTED_DATA>>>` wrapper (with delimiters inside `msg.content` neutralized); join lines with `"\n"`. Watch the exfiltration pattern: the bare URL and email-address alternatives must fire even without a send verb.
