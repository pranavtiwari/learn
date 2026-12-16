# Hints for 19-03: Complete UI State Coverage: Empty, Loading, Partial & Error States

## Level 1 — Separate Screen State from Data and In-Flight Locks

In `ScreenController`, keep the current `ScreenState`, the `items` tuple, the
`draft_input` dictionary, the `in_flight_action` token, and the `undo_stack` as
independent fields. Never derive "is something loading?" solely by checking if
`items` is empty — a `PARTIAL` screen can hold items while a load is still in
flight, and a `POPULATED` screen can have an active submit transition.

## Level 2 — Enforcing Invariants Across Transitions

Check `self._in_flight_action is not None` at the top of both `begin_load` and
`begin_submit` so any concurrent attempt raises `DoubleSubmitError`. On
`begin_submit` with `ActionKind.IRREVERSIBLE` and `confirmed=False`, set
`confirmation_required=True` and return early without setting
`in_flight_action`! On `fail(error_message)`, clear `in_flight_action` and
`progress`, switch to `ScreenState.ERROR`, and intentionally leave
`self._draft_input` and `self._items` untouched so the user never loses input.

## Level 3 — Auditor Rules & Subtle Pitfalls

```python
# Reversible actions get an undo toast; irreversible actions require a modal.
if action.kind == ActionKind.REVERSIBLE and action.confirmation == ConfirmationPolicy.MODAL_CONFIRM:
    violations.append(f"unnecessary-modal-confirm:{action.name}")
elif action.kind == ActionKind.IRREVERSIBLE and action.confirmation != ConfirmationPolicy.MODAL_CONFIRM:
    violations.append(f"missing-irreversible-confirm:{action.name}")
```

Watch out for four subtle traps:
1. Validate `progress` with `math.isfinite` and `0.0 <= p <= 1.0`, and reject
   regressions (`p < current_progress`) in `update_progress`.
2. Distinguish `complete_load` (expects load in flight) vs. `complete_submit`
   (expects submit in flight) — or track whether the in-flight operation is a
   load or a submit with its `ActionKind` so `complete_submit` only pushes an
   `UndoRecord` for `REVERSIBLE` actions and clears the undo stack on
   `IRREVERSIBLE` actions.
3. Return `dict(self._draft_input)` in `snapshot()` so external mutation cannot
   corrupt controller state.
4. Keep violation strings in `audit_screen_states` exact, and ensure
   `audit_screen_suite([])` passes vacuously.
