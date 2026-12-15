# Hints for 09-06: Deterministic Evals, RAG & Sandboxed Tool-Calling Agents

## Level 1 — Sparse Meets Dense, Fused by Rank

BM25 rewards exact rare terms; a hashed embedding rewards shared tokens. Neither score is comparable to the other, so fuse *ranks*, not scores: Reciprocal Rank Fusion adds `1/(k + rank)` per ranking (1-based ranks, `k=60` default). Reuse the BM25 conventions from lesson 01-06 verbatim (`k1=1.5`, `b=0.75`, the `ln(1 + (N-df+.5)/(df+.5))` idf) — this lesson is about fusion, validation, and measurement, not a new BM25.

## Level 2 — Validation Before Call, Errors Back as Messages

The loop's safety invariant: `tool.func` is *only* invoked after `validate_tool_args` returns no errors. Unknown tools and invalid arguments become `{"role": "tool", "error": ...}` messages appended to the conversation so the model can retry; the step counter counts `model_fn` invocations, and exhausting `max_steps` raises `AgentLoopError` carrying `.steps`. In type checking, remember Python's trap: `bool` is a subclass of `int`, so `integer` must reject `True`/`False` explicitly, `number` rejects `bool` but accepts plain `int`, and a `float` (even `3.0`) is not an `integer`.

## Level 3 — Pseudocode & Metric Corner Cases

```text
for step in 1..max_steps:
    resp = model_fn(messages)            # steps += 1
    if resp.type == "final":  return AgentResult(content, steps, calls)
    if resp.type != "tool_call": append error message; continue
    tool = tools.get(resp.name)
    if tool is None: append "unknown tool: ..." message; continue
    errors = validate_tool_args(tool, resp.args)
    if errors: append "invalid arguments: " + "; ".join(errors); continue
    result = tool.func(**args); record call; append {"result": result}
raise AgentLoopError(steps=max_steps)
```

Metric corners that tests pin down: dedupe a doc within one RRF ranking at its first rank; filter non-positive scores in *both* index searches; ties always break by ascending `doc_id`; `recall_at_k` with an empty relevant set is defined as `0.0` here; grounding only considers answer tokens of length >= 3 and requires *every* one to appear in the union of context tokens.
