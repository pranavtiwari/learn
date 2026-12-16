# Lesson 18-07: Feature Flags, Progressive Rollouts & Kill Switches (LaunchDarkly & Statsig)

**Track:** `18-production-observability` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 01-02, 18-02

> Reference: LaunchDarkly documentation (targeting, percentage rollouts, kill switches); Statsig consistent hashing; Martin Fowler, *Feature Toggles*.

---

## 1. Why This Matters

Deploys should be boring: code ships dark, a flag flips it on for 1% of users, then 10%, then everyone — and a **kill switch** turns it off instantly without a rollback deploy. That only works if rollout assignment is **deterministic and sticky**: the same user must land in the same bucket on every evaluation, on every server, forever.

Random-per-request assignment would flicker users in and out of a half-shipped feature. Hashing `(flag_key, user_id)` with a salt gives stickiness, uniform distribution, and no correlation between different flags' rollouts.

---

## 2. Core Mental Model

```text
bucket(flag, user) = md5(f"{salt}:{flag_key}:{user_id}") mod 100   (salt defaults to flag_key)

evaluate(flag, user, attrs):
  1. kill_switch on            -> False  (reason="kill_switch")   # always wins
  2. first matching rule       -> rule.result (reason="rule")
  3. bucket < rollout_percent  -> True   (reason="rollout")
  4. otherwise                 -> False  (reason="rollout")
unknown / corrupt flag         -> False  (reason="default")       # safe fallback
```

### 2.1 Targeting rules

Rules evaluate in order; the first match wins. Operators: `eq`, `neq` (compare `str(attribute)` to the single value), `in`, `not_in` (membership in values), `prefix`, `suffix` (string prefix/suffix of `str(attribute)`). A missing attribute matches **no** rule (safe default: fall through to rollout), including `neq`/`not_in`.

### 2.2 Rollout stickiness

Because the bucket depends only on `(salt, flag_key, user_id)`, raising `rollout_percent` from 10 to 20 keeps every previously-included user included (bucket < 10 implies bucket < 20). Different flag keys (or salts) hash independently, so cohorts do not correlate.

### Failure Modes & Edge Cases

- `rollout_percent` must be an `int` in `[0, 100]` (bool rejected); duplicate flag keys raise `ValueError` on `add_flag`.
- Evaluation **never raises** for unknown flags, non-dict attributes, or malformed rule objects: it returns `False`/`"default"` (or the flag default path skips bad rules). Empty `user_id` still hashes deterministically.
- `Flag` construction validates its own fields (bad operator, empty key, out-of-range rollout raise `ValueError`).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 18-07
```

Open `work/18-07/featureflags.py` and implement (stdlib only):

1. **Model:** `TargetingRule(attribute, operator, values, result=True)`, `Flag(key, default=False, rollout_percent=100, rules=(), kill_switch=False, salt="")`, `Evaluation(value, reason, flag_key, user_id)`.
2. **Hashing:** `consistent_bucket(flag_key, user_id, salt="") -> int` in `[0, 99]`.
3. **Engine:** `FlagEngine(flags=())` with `add_flag(flag)`, `evaluate(flag_key, user_id, attributes=None) -> Evaluation`, `is_enabled(flag_key, user_id, attributes=None) -> bool`.

Run the automated test suite:

```bash
./learn test 18-07
```

---

## 4. Further Reading

- LaunchDarkly Documentation, *Targeting rules*, *Percentage rollouts*, and *Kill switches*.
- Martin Fowler, *FeatureToggle* (martinfowler.com) — toggle types and lifecycle.
- Statsig Documentation, *Consistent hashing* for experiments and gates.
