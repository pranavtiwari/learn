import unittest

from featureflags import Flag, FlagEngine, TargetingRule, consistent_bucket


class TestBucketing(unittest.TestCase):
    def test_deterministic_and_in_range(self):
        for i in range(200):
            b = consistent_bucket("new-checkout", f"user-{i}")
            self.assertTrue(0 <= b <= 99)
            self.assertEqual(b, consistent_bucket("new-checkout", f"user-{i}"))

    def test_salt_and_key_decorrelate(self):
        plain = {consistent_bucket("flag-a", f"u{i}") for i in range(50)}
        salted = {consistent_bucket("flag-a", f"u{i}", salt="exp-1") for i in range(50)}
        other = {consistent_bucket("flag-b", f"u{i}") for i in range(50)}
        self.assertNotEqual(plain, salted)
        self.assertNotEqual(plain, other)

    def test_uniform_distribution(self):
        buckets = [consistent_bucket("rollout-flag", f"user-{i}") for i in range(2000)]
        enabled = sum(1 for b in buckets if b < 25)
        # ~25% of 2000 = 500; generous deterministic bounds for md5 uniformity.
        self.assertTrue(400 <= enabled <= 600, enabled)


class TestEvaluation(unittest.TestCase):
    def test_rollout_stickiness_monotonic(self):
        engine10 = FlagEngine([Flag("feat", rollout_percent=10)])
        engine20 = FlagEngine([Flag("feat", rollout_percent=20)])
        users = [f"user-{i}" for i in range(500)]
        in10 = {u for u in users if engine10.is_enabled("feat", u)}
        in20 = {u for u in users if engine20.is_enabled("feat", u)}
        self.assertTrue(in10)
        self.assertTrue(in10 <= in20)
        self.assertEqual(engine10.evaluate("feat", users[0]).reason, "rollout")

    def test_zero_and_full_rollout(self):
        self.assertFalse(FlagEngine([Flag("f", rollout_percent=0)]).is_enabled("f", "anyone"))
        self.assertTrue(FlagEngine([Flag("f", rollout_percent=100)]).is_enabled("f", "anyone"))

    def test_kill_switch_wins_over_rules_and_rollout(self):
        flag = Flag(
            "feat",
            rollout_percent=100,
            rules=(TargetingRule("plan", "eq", ("pro",), True),),
            kill_switch=True,
        )
        ev = FlagEngine([flag]).evaluate("feat", "u1", {"plan": "pro"})
        self.assertFalse(ev.value)
        self.assertEqual(ev.reason, "kill_switch")

    def test_rules_first_match_and_operators(self):
        flag = Flag(
            "feat",
            rollout_percent=0,
            rules=(
                TargetingRule("plan", "eq", ("enterprise",), True),
                TargetingRule("country", "in", ("US", "CA"), True),
                TargetingRule("email", "suffix", ("@example.com",), False),
                TargetingRule("tier", "prefix", ("gold",), True),
            ),
        )
        engine = FlagEngine([flag])
        self.assertTrue(engine.is_enabled("feat", "u", {"plan": "enterprise"}))
        self.assertTrue(engine.is_enabled("feat", "u", {"country": "CA"}))
        ev = engine.evaluate("feat", "u", {"email": "a@example.com"})
        self.assertEqual((ev.value, ev.reason), (False, "rule"))
        self.assertTrue(engine.is_enabled("feat", "u", {"tier": "gold-plus"}))
        # Missing attribute matches no rule -> falls through to 0% rollout.
        ev2 = engine.evaluate("feat", "u", {})
        self.assertEqual((ev2.value, ev2.reason), (False, "rollout"))
        # neq/not_in basics via a second flag
        flag2 = Flag("g", rollout_percent=0, rules=(TargetingRule("env", "neq", ("prod",), True), TargetingRule("env", "not_in", ("prod", "dev"), True)))
        engine2 = FlagEngine([flag2])
        self.assertTrue(engine2.is_enabled("g", "u", {"env": "staging"}))
        self.assertFalse(engine2.is_enabled("g", "u", {"env": "prod"}))

    def test_unknown_and_corrupt_inputs_fall_back(self):
        engine = FlagEngine([Flag("feat", rollout_percent=100)])
        ev = engine.evaluate("missing-flag", "u1")
        self.assertEqual((ev.value, ev.reason), (False, "default"))
        # Non-dict attributes: treated as {} so 100% rollout still applies.
        self.assertTrue(engine.is_enabled("feat", "u1", attributes="not-a-dict"))
        # Corrupt rule object (duck-typed junk) is skipped, rollout applies.
        class Junk:
            pass
        flag = Flag("junky", rollout_percent=100)
        object.__setattr__(flag, "rules", (Junk(),))
        self.assertTrue(FlagEngine([flag]).is_enabled("junky", "u1", {"a": "b"}))


class TestValidation(unittest.TestCase):
    def test_flag_validation(self):
        for make in (
            lambda: Flag(""),
            lambda: Flag("f", rollout_percent=101),
            lambda: Flag("f", rollout_percent=-1),
            lambda: Flag("f", rollout_percent=True),
            lambda: TargetingRule("a", "contains", ("x",)),
            lambda: TargetingRule("a", "eq", ("x", "y")),
            lambda: TargetingRule("", "eq", ("x",)),
        ):
            with self.assertRaises(ValueError):
                make()

    def test_duplicate_flag_rejected(self):
        engine = FlagEngine([Flag("f")])
        with self.assertRaises(ValueError):
            engine.add_flag(Flag("f"))


if __name__ == "__main__":
    unittest.main()
