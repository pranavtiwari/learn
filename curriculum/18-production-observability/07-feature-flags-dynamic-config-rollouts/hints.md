# Hints for 18-07: Feature Flags & Progressive Rollouts

## Level 1 — Hash the Identity, Compare to the Percentage

Bucket = `md5(f"{salt or flag_key}:{flag_key}:{user_id}") mod 100`. Evaluation order is fixed: kill switch, rules in order, rollout comparison, safe default. Stickiness and monotonic rollout growth (10% → 20% never evicts anyone) fall out of comparing the *same* bucket to a larger threshold.

## Level 2 — Fallback Is a Feature, Not an Error Path

`evaluate` must never raise on bad input: unknown flag, non-dict attributes, or a rule object missing fields all degrade to `False`/`"default"` (malformed rules are skipped). Construction-time validation (`Flag.__post_init__`) is where *programmer* errors raise `ValueError` — runtime evaluation is for *data* errors.

### Validation checklist

- `rollout_percent` bool/non-int/outside `[0, 100]`: `ValueError`
- Duplicate `add_flag` key: `ValueError`
- Unknown operator at construction: `ValueError`; at evaluation (corrupt object): skip rule

## Level 3 — Core Logic

```python
def consistent_bucket(flag_key, user_id, salt=""):
    digest = hashlib.md5(f"{salt or flag_key}:{flag_key}:{user_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 100

def evaluate(self, flag_key, user_id, attributes=None):
    flag = self._flags.get(flag_key)
    if flag is None:
        return Evaluation(False, "default", flag_key, user_id)
    if flag.kill_switch:
        return Evaluation(False, "kill_switch", flag_key, user_id)
    attrs = attributes if isinstance(attributes, dict) else {}
    for rule in flag.rules:
        if _rule_matches(rule, attrs):
            return Evaluation(bool(rule.result), "rule", flag_key, user_id)
    return Evaluation(consistent_bucket(flag_key, user_id, flag.salt) < flag.rollout_percent, "rollout", flag_key, user_id)
```

Pitfall: use md5/sha256, never Python's salted `hash()` — buckets must agree across processes and restarts.
