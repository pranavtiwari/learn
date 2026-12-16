# Lesson 19-02: Interaction Laws: Fitts's Law, Hick's Law & Working Memory

**Track:** `19-ux-hci` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min  
**Prerequisite:** 15-04

> Reference: [Shannon Information Theory](../../../papers/shannon-information-theory.md); Paul Fitts (1954); W. E. Hick (1952); George Miller (1956). Self-contained geometry model: define `Rect`/`Target` locally without importing Track 15's DOM engine.

---

## 1. Why This Matters

Every graphical interface is bounded by human motor control and working memory. Moving a cursor or thumb to a 14 px icon tucked 600 px across a screen takes measurably longer—and triggers far more misclicks—than hitting a 48 px button next to the active pointer. Choosing among 28 unsorted menu items takes measurably longer than picking from 4 grouped actions. Asking a user to *recall* undocumented shortcuts or unlabeled icon meanings forces them to exhaust scarce **working memory** (`7 +/- 2` chunks) instead of relying on **recognition** of visible labels.

Instead of treating usability as subjective taste, HCI expresses all three constraints quantitatively. **Fitts's law** predicts motor acquisition time from target distance and effective width; the **Hick-Hyman law** predicts choice-reaction time logarithmically in the number of visible options; and **Miller's chunk limit** bounds how many simultaneous visible controls belong in a single menu before progressive disclosure is required. In this lesson, you turn laid-out bounding boxes and menu definitions into a deterministic interaction-law analyzer that pinpoints slow targets, overcrowded menus, and recognition-vs-recall failures.

---

## 2. Core Mental Model

### 2.1 Fitts's Law (Shannon Formulation)

For a pointer starting at `start = (sx, sy)` and moving to a laid-out `Rect(x, y, width, height)` whose center is `(cx, cy) = (x + width / 2, y + height / 2)`:

```text
start (sx, sy) ─────────── D = hypot(cx - sx, cy - sy) ───────────> [   Target   ] H
                                                                    [   (cx, cy) ]
                                                                          W_box
effective_width W = min(rect.width, rect.height)
ID = log2(D / W + 1)            # bits of difficulty (Shannon form)
MT = a_ms + b_ms * ID           # defaults: a_ms = 200.0, b_ms = 150.0
```

Using `W = min(rect.width, rect.height)` is conservatively accurate for arbitrary pointer approach angles (the narrowest axis constrains hit accuracy). The Shannon `+ 1` inside `log2` guarantees `ID == 0.0` when `D == 0` (already inside target center) and `ID == 1.0` when `D == W`.

### 2.2 Hick's Law & Working-Memory Limits

Choice-reaction time scales with the information entropy (in bits) of `n_choices` equally probable options:

```text
hick_time_ms(n_choices, per_bit_ms=150.0) = per_bit_ms * log2(n_choices + 1)
```

For `per_bit_ms = 150.0`: `1` choice -> `150.0 ms`, `3` choices -> `300.0 ms`, `7` choices -> `450.0 ms`, `15` choices -> `600.0 ms`. Only **visible** choices count toward `hick_time_ms` and Miller's working-memory bounds (`warn_above=7`, `fail_above=9`), because hiding secondary actions behind progressive disclosure genuinely lowers cognitive load. However, hidden choices without `disclosure_available=True` are invisible syntax users must *recall*, which triggers a violation.

### 2.3 Target, Menu, and Interface Analyzers

1. **`analyze_targets(targets, start=(0.0, 0.0), *, min_target_px=24.0, a_ms=200.0, b_ms=150.0)`** evaluates each `Target` in order and returns `list[TargetReport]`, collecting violations verbatim:
   - `"hidden-target"`: `not target.visible`
   - `"unlabeled-target"`: `target.visible` and `target.label` is `None` or blank whitespace (note: hidden targets are not also flagged `"unlabeled-target"`)
   - `"too-small"`: `min(rect.width, rect.height) < min_target_px` (exact `24.0` px passes)
2. **`analyze_menu(name, options, *, disclosure_available=False, warn_above=7, fail_above=9)`** returns `MenuReport`:
   - `visible_choices`, `hidden_choices`, and `hick_ms` (`0.0` when `visible_choices == 0`, else `hick_time_ms(visible_choices)`).
   - Violations (in order): `"no-visible-choices"` if `visible == 0`; for each visible option with blank/`None` label append `"unlabeled-choice"` (and additionally `"icon-only-without-label"` if `icon_only=True`); `"hidden-options-without-disclosure"` if `hidden > 0 and not disclosure_available`; `"exceeds-working-memory"` if `visible > fail_above`.
   - Warnings: `("working-memory-load",)` when `warn_above < visible <= fail_above`.
3. **`analyze_interface(targets, menus, *, start=(0.0, 0.0), min_target_px=24.0, disclosure_available=False)`** returns `InterfaceReport`:
   - Prefixes target violations as `"target:<id>:<violation>"` and menu violations as `"menu:<name>:<violation>"`.
   - Sets `slowest_target_id` to the `target_id` with maximum `predicted_ms` (`None` if no targets; ties break by first occurrence).
   - `passed` is `True` iff `violations` is empty (warnings do not fail an interface).

### Failure Modes & Edge Cases

- **Invalid numeric and integer arguments:** `fitts_index_of_difficulty` raises `ValueError` for negative/non-finite `distance` or `width <= 0` / non-finite `width`. `predicted_move_time_ms` raises `ValueError` for negative/non-finite `a_ms` or `b_ms`. `hick_time_ms` rejects `bool` (`isinstance(True, int)` in Python!) and non-`int` or `n_choices < 1` or negative/non-finite `per_bit_ms` with `ValueError`.
- **Geometry validation:** `Rect` rejects negative or non-finite coordinates/dimensions; `Target` rejects blank `id` or zero `width`/`height` (already enforced by the provided dataclasses).
- **Menu threshold validation:** `analyze_menu` rejects blank `name`, `warn_above < 0`, or `fail_above < warn_above` with `ValueError`.
- **Boundary inclusivity:** A `24.0 x 24.0` target passes `min_target_px=24.0`; `23.9` fails. `9` visible menu choices produces only a warning; `10` produces `"exceeds-working-memory"`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 19-02
```

Open `work/19-02/interaction.py` (Python stdlib only; `Rect`, `Target`, `TargetReport`, `ChoiceOption`, `MenuReport`, and `InterfaceReport` are provided) and implement:

```python
def fitts_index_of_difficulty(distance: float, width: float) -> float
def predicted_move_time_ms(distance: float, width: float, a_ms: float = 200.0, b_ms: float = 150.0) -> float
def hick_time_ms(n_choices: int, per_bit_ms: float = 150.0) -> float
def analyze_targets(
    targets: Iterable[Target],
    start: tuple[float, float] = (0.0, 0.0),
    *,
    min_target_px: float = 24.0,
    a_ms: float = 200.0,
    b_ms: float = 150.0,
) -> list[TargetReport]
def analyze_menu(
    name: str,
    options: Sequence[ChoiceOption],
    *,
    disclosure_available: bool = False,
    warn_above: int = 7,
    fail_above: int = 9,
) -> MenuReport
def analyze_interface(
    targets: Iterable[Target],
    menus: Iterable[tuple[str, Sequence[ChoiceOption]]],
    *,
    start: tuple[float, float] = (0.0, 0.0),
    min_target_px: float = 24.0,
    disclosure_available: bool = False,
) -> InterfaceReport
```

Run the automated test suite:

```bash
./learn test 19-02
./learn test 19-02 --solution
```

---

## 4. Further Reading

- Claude E. Shannon, *A Mathematical Theory of Communication* — [papers/shannon-information-theory.md](../../../papers/shannon-information-theory.md).
- Paul M. Fitts, *The Information Capacity of the Human Motor System in Controlling the Amplitude of Movement* (1954).
- W. E. Hick (1952) & R. Hyman (1953), choice reaction time studies; George A. Miller, *The Magical Number Seven, Plus or Minus Two* (1956).
- Nielsen Norman Group, "Fitts's Law and Its Applications in UX" and "Recognition Rather Than Recall".
