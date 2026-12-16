# Lesson 19-03: Complete UI State Coverage: Empty, Loading, Partial & Error States

**Track:** `19-ux-hci` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 15-02

> Reference: this lesson models UI state machines and completeness auditing as a
> self-contained Python module. Define all dataclasses and enums locally; do not
> import Track 15 code.

---

## 1. Why This Matters

Most UI bugs are not pixel alignment defects — they are missing screen states.
Engineers design and test the happy path when a screen is **populated** with
clean data, leaving four other states to fail silently in production:

1. **Empty** on first-run onboarding or zero search results, showing a blank
   canvas instead of guidance and a primary call to action.
2. **Loading** without visible or deterministic status, causing users to think
   the click was dropped and click Submit twice.
3. **Partial** when streamed batches, paginated chunks, or multi-service widgets
   arrive out of order — either hiding already-loaded items behind a full-screen
   spinner or failing to indicate that more data is still arriving.
4. **Error** after a failed form submission or network timeout, wiping out the
   user's typed form draft and forcing them to re-enter everything from scratch.

Beyond the five screen states, interaction safety rests on two behavioral
principles from human-computer interaction: **visibility of system status**
(Nielsen's first heuristic) and **reversible actions over modal confirmations**.
Blocking every button click with `"Are you sure?"` trains users to click OK
without reading; reserving modal confirmation strictly for **irreversible**
operations while supporting **undo** for reversible ones keeps workflows fast
and safe simultaneously.

---

## 2. Core Mental Model

### 2.1 The Five-State Screen Machine

Every data-driven screen transitions deterministically across five explicit
states (`ScreenState`):

```text
               begin_load() / begin_submit()
  +--------+ ---------------------------------> +---------+
  | EMPTY  | <--------------------------------- | LOADING |
  +--------+     complete_load([])              +----+----+
       ^                                             |
       |                               update_progress(p < 1, partial_items)
       |                                             v
  +-----------+   complete_load(items)          +---------+
  | POPULATED | <------------------------------ | PARTIAL |
  +-----------+                                 +----+----+
       ^    |                                        |
       |    +-------- fail(msg) ---------------------+
       |                                             |
       |         fail(msg)                           v
       +--------------------------------------- +---------+
                (draft_input preserved!)        |  ERROR  |
                                                +---------+
```

Three invariants hold across every transition in `ScreenController`:

- **Double-submit guard:** While any load or submit action is in flight
  (`in_flight_action is not None`), calling `begin_load` or `begin_submit` must
  raise `DoubleSubmitError` instead of launching a second concurrent request.
- **Draft preservation on failure:** `draft_input` (user form entries set via
  `set_draft`) is preserved untouched across `begin_load`, `update_progress`,
  `begin_submit`, and `fail`. Only `complete_submit(..., clear_draft=True)` may
  clear the draft after confirmed success.
- **Deterministic progress & status:** Every state exposes a human-readable
  `status_message`. During `LOADING` and `PARTIAL`, `progress` is a finite
  value in `[0.0, 1.0]` that increases monotonically (`new_progress >= current`).

### 2.2 Reversible Undo vs. Irreversible Confirmation

`ActionKind` distinguishes `REVERSIBLE` actions from `IRREVERSIBLE` ones:

- **Reversible actions** (`recommend_confirmation(ActionKind.REVERSIBLE)` →
  `ConfirmationPolicy.UNDO_TOAST`): execute immediately without a blocking
  modal dialog, and push an `UndoRecord` so `undo()` restores `items` and
  recomputes `EMPTY` vs. `POPULATED`.
- **Irreversible actions** (`recommend_confirmation(ActionKind.IRREVERSIBLE)` →
  `ConfirmationPolicy.MODAL_CONFIRM`): calling `begin_submit(..., kind=ActionKind.IRREVERSIBLE, confirmed=False)`
  must **not** start execution; instead it sets `confirmation_required=True` and
  leaves `in_flight_action=None`. Passing `confirmed=True` executes the action
  and clears the undo stack (since an irreversible action cannot be undone).

### 2.3 Failure Modes & Edge Cases

- **Invalid inputs:** Empty `action_name`, empty `error_message`, empty `field`
  name in `set_draft`, non-finite or out-of-range `progress` (`< 0.0` or `> 1.0`),
  regressing `progress` in `update_progress`, calling `update_progress` outside
  `LOADING`/`PARTIAL`, calling `complete_load`/`complete_submit`/`fail` when no
  load or submit is in flight, or calling `undo()` when no undo record exists or
  an action is in flight must all raise `ValueError`.
- **Partial vs. complete boundary:** Calling `update_progress(1.0, partial_items=...)`
  keeps the screen in `LOADING` if `partial_items` is empty/omitted, or
  transitions to `PARTIAL` only when `partial_items` is non-empty and `progress < 1.0`.
  Final transition to `POPULATED`/`EMPTY` happens explicitly in `complete_load`.
- **Snapshot isolation:** Mutating the `dict` returned inside `ScreenSnapshot.draft_input`
  must never mutate the controller's internal draft state.
- **Auditor completeness & ordering:** `audit_screen_states(spec)` checks all five
  `REQUIRED_STATES`, validates per-state invariants (`renders_ui`, `shows_status`,
  `deterministic_progress` on `LOADING`, `preserves_input` and `offers_recovery` on
  `ERROR`, `offers_recovery` on `EMPTY`), and validates every `ActionSpec` for
  `disables_while_in_flight` and confirmation policy alignment.

### 2.4 Exact Starter API

Implement the following symbols in `ui_state.py` (dataclasses, enums, and
`DoubleSubmitError` are pre-defined in starter):

- **Enums & constants:**
  - `ScreenState`: `EMPTY`, `LOADING`, `PARTIAL`, `ERROR`, `POPULATED`
  - `REQUIRED_STATES`: tuple of all 5 `ScreenState` values in canonical order
  - `ActionKind`: `REVERSIBLE`, `IRREVERSIBLE`
  - `ConfirmationPolicy`: `NONE`, `UNDO_TOAST`, `MODAL_CONFIRM`
  - `DoubleSubmitError(RuntimeError)`
- **Dataclasses (frozen):**
  - `StateSpec(state, renders_ui=True, shows_status=True, preserves_input=True, offers_recovery=True, deterministic_progress=False)`
  - `ActionSpec(name, kind, disables_while_in_flight=True, confirmation=ConfirmationPolicy.UNDO_TOAST)`
  - `ScreenSpec(name, states=(), actions=())`
  - `UndoRecord(action_name, previous_items, previous_state)`
  - `ScreenSnapshot(state, items, draft_input, in_flight_action, status_message, progress, error_message, undo_available, confirmation_required)`
  - `StateAuditReport(name, covered_states, missing_states, violations, score, passed)`
  - `AuditSuiteReport(reports, failing_names, passed)`
- **Functions & Controller:**
  - `recommend_confirmation(kind: ActionKind) -> ConfirmationPolicy`
  - `audit_screen_states(spec: ScreenSpec) -> StateAuditReport`:
    Exact violation strings:
    - `"missing-state:<state>"` for each missing state in `REQUIRED_STATES`
    - `"duplicate-state:<state>"` if a state appears more than once in `spec.states`
    - `"unrendered-state:<state>"` if `not s.renders_ui`
    - `"hidden-status:<state>"` if `not s.shows_status`
    - `"nondeterministic-progress:loading"` if `s.state == ScreenState.LOADING and not s.deterministic_progress`
    - `"lost-input-on-error"` if `s.state == ScreenState.ERROR and not s.preserves_input`
    - `"missing-error-recovery"` if `s.state == ScreenState.ERROR and not s.offers_recovery`
    - `"missing-empty-action"` if `s.state == ScreenState.EMPTY and not s.offers_recovery`
    - `"missing-double-submit-guard:<action.name>"` if `not action.disables_while_in_flight`
    - `"unnecessary-modal-confirm:<action.name>"` if `action.kind == ActionKind.REVERSIBLE and action.confirmation == ConfirmationPolicy.MODAL_CONFIRM`
    - `"missing-irreversible-confirm:<action.name>"` if `action.kind == ActionKind.IRREVERSIBLE and action.confirmation != ConfirmationPolicy.MODAL_CONFIRM`
    `score = max(0, 100 - 15 * len(violations))`; `passed = not violations`.
  - `audit_screen_suite(specs: list[ScreenSpec]) -> AuditSuiteReport`
  - `ScreenController(initial_items: tuple[str, ...] | list[str] = ())`:
    - `snapshot() -> ScreenSnapshot`
    - `set_draft(field: str, value: str) -> ScreenSnapshot`
    - `begin_load(*, progress: float = 0.0, status: str = "Loading...") -> ScreenSnapshot`
    - `update_progress(progress: float, *, partial_items: list[str] | tuple[str, ...] | None = None, status: str | None = None) -> ScreenSnapshot`
    - `complete_load(items: list[str] | tuple[str, ...]) -> ScreenSnapshot`
    - `begin_submit(action_name: str, *, kind: ActionKind = ActionKind.REVERSIBLE, confirmed: bool = False) -> ScreenSnapshot`
    - `complete_submit(new_items: list[str] | tuple[str, ...], *, clear_draft: bool = True) -> ScreenSnapshot`
    - `fail(error_message: str) -> ScreenSnapshot`
    - `undo() -> ScreenSnapshot`

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 19-03
```

Open `work/19-03/ui_state.py` and implement `recommend_confirmation`,
`audit_screen_states`, `audit_screen_suite`, and `ScreenController` per §2.
Ensure every invariant — double-submit rejection, preserved form drafts on error,
monotonic deterministic progress, and reversible undo vs. irreversible modal
gating — holds cleanly.

Run the automated test suite:

```bash
./learn test 19-03
./learn test 19-03 --solution
```

---

## 4. Further Reading

- Jakob Nielsen, "10 Usability Heuristics for User Interface Design" — Heuristic #1 (Visibility of System Status) and Heuristic #3 (User Control and Freedom).
- Scott Hurff, "The Nine States of Design" — why empty, loading, partial, and error states define product quality.
- Jef Raskin, *The Humane Interface* — modelessness, habit formation, and why confirmation dialogs fail.
- Luke Wroblewski, "Skeleton Screens & Progressive Loading Patterns."
