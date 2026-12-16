"""Tests for lesson 09-04: training loop, AdamW, TinyLM, checkpointing."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

from training import (
    AdamW,
    CosineSchedule,
    TinyLM,
    Trainer,
    clip_grad_norm,
    load_checkpoint,
    save_checkpoint,
    softmax_cross_entropy,
)


class TestCrossEntropy(unittest.TestCase):
    def test_uniform_logits(self):
        loss, grads = softmax_cross_entropy([[0.0, 0.0, 0.0]], [2])
        self.assertAlmostEqual(loss, math.log(3.0), places=12)
        for j in range(3):
            expected = (1.0 / 3.0) - (1.0 if j == 2 else 0.0)
            self.assertAlmostEqual(grads[0][j], expected, places=12)

    def test_numerically_stable_large_logits(self):
        loss, grads = softmax_cross_entropy([[1000.0, 1001.0, -1000.0]], [1])
        # Independent expectation: log(1 + e^-1 + e^-2001)
        expected = math.log(1.0 + math.exp(-1.0) + math.exp(-2001.0))
        self.assertAlmostEqual(loss, expected, places=9)
        self.assertTrue(math.isfinite(loss))
        self.assertAlmostEqual(sum(grads[0]), 0.0, places=12)

    def test_mean_over_batch_and_grad_scaling(self):
        logits = [[2.0, 0.0], [0.0, 2.0]]
        loss, grads = softmax_cross_entropy(logits, [0, 1])
        p = 1.0 / (1.0 + math.exp(-2.0))  # prob. of correct class
        self.assertAlmostEqual(loss, -math.log(p), places=12)
        # grad = (softmax - onehot) / N, N=2
        self.assertAlmostEqual(grads[0][0], (p - 1.0) / 2.0, places=12)
        self.assertAlmostEqual(grads[0][1], (1.0 - p) / 2.0, places=12)

    def test_grad_matches_finite_differences(self):
        logits = [[0.3, -1.2, 2.0], [1.5, 0.1, -0.4]]
        targets = [2, 0]
        _, grads = softmax_cross_entropy(logits, targets)
        eps = 1e-6
        for i in range(2):
            for j in range(3):
                plus = [row[:] for row in logits]
                minus = [row[:] for row in logits]
                plus[i][j] += eps
                minus[i][j] -= eps
                lp, _ = softmax_cross_entropy(plus, targets)
                lm, _ = softmax_cross_entropy(minus, targets)
                numeric = (lp - lm) / (2 * eps)
                self.assertAlmostEqual(grads[i][j], numeric, delta=1e-4)

    def test_validation(self):
        with self.assertRaises(ValueError):
            softmax_cross_entropy([], [])
        with self.assertRaises(ValueError):
            softmax_cross_entropy([[1.0, 2.0]], [])
        with self.assertRaises(ValueError):
            softmax_cross_entropy([[1.0, 2.0]], [2])  # out of range
        with self.assertRaises(ValueError):
            softmax_cross_entropy([[1.0, 2.0]], [-1])
        with self.assertRaises(ValueError):
            softmax_cross_entropy([[1.0, 2.0]], [True])  # type: ignore[list-item]
        with self.assertRaises(ValueError):
            softmax_cross_entropy([[1.0], [1.0, 2.0]], [0, 1])  # ragged
        with self.assertRaises(ValueError):
            softmax_cross_entropy([[]], [0])


class TestClipGradNorm(unittest.TestCase):
    def test_no_clip_when_under(self):
        clipped, norm = clip_grad_norm([3.0, 4.0], 10.0)
        self.assertAlmostEqual(norm, 5.0)
        self.assertEqual(clipped, [3.0, 4.0])

    def test_exact_scaling_when_over(self):
        clipped, norm = clip_grad_norm([3.0, 4.0], 2.5)
        self.assertAlmostEqual(norm, 5.0)
        self.assertAlmostEqual(clipped[0], 1.5)
        self.assertAlmostEqual(clipped[1], 2.0)
        new_norm = math.sqrt(sum(g * g for g in clipped))
        self.assertAlmostEqual(new_norm, 2.5, places=12)

    def test_returns_copy_and_empty(self):
        src = [1.0, 2.0]
        clipped, _ = clip_grad_norm(src, 100.0)
        clipped[0] = 99.0
        self.assertEqual(src[0], 1.0)
        clipped2, norm2 = clip_grad_norm([], 1.0)
        self.assertEqual(clipped2, [])
        self.assertEqual(norm2, 0.0)

    def test_invalid_max_norm(self):
        with self.assertRaises(ValueError):
            clip_grad_norm([1.0], 0.0)
        with self.assertRaises(ValueError):
            clip_grad_norm([1.0], -1.0)

    def test_large_grad_no_overflow(self):
        clipped, norm = clip_grad_norm([1e200], 1.0)
        self.assertEqual(norm, 1e200)
        self.assertAlmostEqual(clipped[0], 1.0, places=12)


class TestCosineSchedule(unittest.TestCase):
    def test_warmup_values(self):
        s = CosineSchedule(lr_max=0.1, lr_min=0.0, warmup_steps=10, total_steps=110)
        self.assertAlmostEqual(s.lr_at(0), 0.01)    # lr_max * 1/10
        self.assertAlmostEqual(s.lr_at(4), 0.05)    # lr_max * 5/10
        self.assertAlmostEqual(s.lr_at(9), 0.1)     # peak at end of warmup
        # step == warmup is start of cosine phase -> still lr_max
        self.assertAlmostEqual(s.lr_at(10), 0.1)

    def test_cosine_endpoints_and_midpoint(self):
        s = CosineSchedule(lr_max=0.1, lr_min=0.02, warmup_steps=10, total_steps=110)
        self.assertAlmostEqual(s.lr_at(10), 0.1)
        # halfway through decay: progress=0.5 -> lr_min + 0.5*(range)*(1+cos(pi/2))
        self.assertAlmostEqual(s.lr_at(60), 0.02 + 0.5 * 0.08 * 1.0)
        self.assertAlmostEqual(s.lr_at(110), 0.02)
        self.assertAlmostEqual(s.lr_at(9999), 0.02)  # beyond total -> lr_min

    def test_no_warmup(self):
        s = CosineSchedule(lr_max=0.1, lr_min=0.0, warmup_steps=0, total_steps=100)
        self.assertAlmostEqual(s.lr_at(0), 0.1)
        self.assertAlmostEqual(s.lr_at(50), 0.05)
        self.assertAlmostEqual(s.lr_at(100), 0.0)

    def test_monotonic_decay_after_warmup(self):
        s = CosineSchedule(0.1, 0.01, 5, 105)
        vals = [s.lr_at(i) for i in range(5, 106)]
        for a, b in zip(vals, vals[1:]):
            self.assertGreaterEqual(a + 1e-12, b)

    def test_validation(self):
        with self.assertRaises(ValueError):
            CosineSchedule(0.1, 0.0, 10, 10)   # total must exceed warmup
        with self.assertRaises(ValueError):
            CosineSchedule(0.1, 0.0, -1, 10)
        with self.assertRaises(ValueError):
            CosineSchedule(0.01, 0.1, 0, 10)   # lr_max < lr_min
        with self.assertRaises(ValueError):
            CosineSchedule(0.1, -0.1, 0, 10)
        with self.assertRaises(ValueError):
            CosineSchedule(0.1, 0.0, 0, 10).lr_at(-1)


class TestAdamW(unittest.TestCase):
    def test_one_step_hand_check(self):
        # p=1, g=0.1, lr=0.1, wd=0.01, betas=(0.9, 0.999), eps=1e-8
        # decay first: p = 1 - 0.1*0.01*1 = 0.999
        # m=0.01, mhat=0.1; v=1e-5, vhat=0.01, sqrt=0.1
        # p = 0.999 - 0.1 * 0.1/(0.1+1e-8) ~= 0.899
        opt = AdamW(lr=0.1, weight_decay=0.01)
        p = [1.0]
        opt.step(p, [0.1])
        expected = 0.999 - 0.1 * 0.1 / (0.1 + 1e-8)
        self.assertAlmostEqual(p[0], expected, delta=1e-9)
        self.assertAlmostEqual(p[0], 0.899, delta=1e-6)
        self.assertAlmostEqual(opt.m[0], 0.01, places=12)
        self.assertAlmostEqual(opt.v[0], 1e-5, places=12)
        self.assertEqual(opt.t, 1)

    def test_zero_grad_decay_only_shrinks(self):
        opt = AdamW(lr=0.1, weight_decay=0.1)
        p = [2.0, -1.0]
        opt.step(p, [0.0, 0.0])
        # no gradient contribution; decay: p *= (1 - lr*wd) = 0.99
        self.assertAlmostEqual(p[0], 2.0 * 0.99, places=12)
        self.assertAlmostEqual(p[1], -1.0 * 0.99, places=12)

    def test_no_decay_when_wd_zero_and_zero_grad(self):
        opt = AdamW(lr=0.1, weight_decay=0.0)
        p = [1.5]
        opt.step(p, [0.0])
        self.assertAlmostEqual(p[0], 1.5, places=12)

    def test_lr_override(self):
        opt = AdamW(lr=1e-3, weight_decay=0.0)
        p = [1.0]
        opt.step(p, [0.1], lr=0.1)
        self.assertAlmostEqual(p[0], 1.0 - 0.1 * 0.1 / (0.1 + 1e-8), delta=1e-9)

    def test_constant_grad_moves_at_lr_per_step(self):
        # With constant g, bias-corrected mhat=g, vhat=g^2 every step,
        # so each step moves p by ~lr (sign of g).
        opt = AdamW(lr=0.05, weight_decay=0.0)
        p = [0.0]
        for _ in range(5):
            opt.step(p, [0.3])
        self.assertAlmostEqual(p[0], -0.25, delta=1e-6)
        self.assertEqual(opt.t, 5)

    def test_size_mismatch(self):
        opt = AdamW()
        with self.assertRaises(ValueError):
            opt.step([1.0, 2.0], [0.1])
        opt.step([1.0, 2.0], [0.1, 0.1])
        with self.assertRaises(ValueError):
            opt.step([1.0], [0.1])  # state sized for 2

    def test_empty_params_repeated_steps(self):
        opt = AdamW()
        opt.step([], [])
        opt.step([], [])
        self.assertEqual(opt.t, 2)
        with self.assertRaises(ValueError):
            opt.step([1.0], [0.1])  # state already initialized for 0 params

    def test_invalid_load_state_dict(self):
        opt = AdamW()
        base = opt.state_dict()
        for bad_patch in (
            {"lr": -1.0},
            {"betas": [0.9]},
            {"betas": [1.0, 0.999]},
            {"betas": [0.9, -0.1]},
            {"eps": 0.0},
            {"weight_decay": -0.01},
            {"t": -1},
            {"t": True},
            {"m": [0.0], "v": []},
        ):
            bad = dict(base, **bad_patch)
            with self.assertRaises(ValueError):
                opt.load_state_dict(bad)

    def test_validation(self):
        with self.assertRaises(ValueError):
            AdamW(lr=-0.1)
        with self.assertRaises(ValueError):
            AdamW(betas=(0.9, 1.0))
        with self.assertRaises(ValueError):
            AdamW(betas=(-0.1, 0.9))
        with self.assertRaises(ValueError):
            AdamW(eps=0.0)
        with self.assertRaises(ValueError):
            AdamW(weight_decay=-0.1)

    def test_state_dict_roundtrip(self):
        opt = AdamW(lr=0.01, weight_decay=0.05)
        p = [1.0, 2.0]
        opt.step(p, [0.2, -0.1])
        opt.step(p, [0.1, 0.1])
        state = opt.state_dict()
        opt2 = AdamW(lr=9.9, weight_decay=9.9)
        opt2.load_state_dict(state)
        self.assertEqual(opt2.m, opt.m)
        self.assertEqual(opt2.v, opt.v)
        self.assertEqual(opt2.t, opt.t)
        self.assertEqual(opt2.lr, opt.lr)
        self.assertEqual(tuple(opt2.betas), opt.betas)
        # continued stepping must match the original optimizer exactly
        p1, p2 = list(p), list(p)
        opt.step(p1, [0.05, -0.05])
        opt2.step(p2, [0.05, -0.05])
        self.assertEqual(p1, p2)


class TestTinyLM(unittest.TestCase):
    def setUp(self):
        self.model = TinyLM(vocab_size=8, d_model=4, context_len=4, seed=0)

    def test_param_layout_and_roundtrip(self):
        params = self.model.get_params()
        self.assertEqual(len(params), 8 * 4 * 2 + 8)
        self.assertEqual(len(params), self.model.num_params())
        # get_params returns a copy
        params[0] = 12345.0
        self.assertNotEqual(self.model.get_params()[0], 12345.0)
        # set/get roundtrip
        flat = [0.01 * i - 0.3 for i in range(len(params))]
        self.model.set_params(flat)
        self.assertEqual(self.model.get_params(), flat)
        with self.assertRaises(ValueError):
            self.model.set_params([1.0, 2.0])

    def test_logits_shape_and_validation(self):
        out = self.model.logits([0, 1, 2, 3])
        self.assertEqual(len(out), 8)
        with self.assertRaises(ValueError):
            self.model.logits([0, 1, 2])          # wrong length
        with self.assertRaises(ValueError):
            self.model.logits([0, 1, 2, 8])       # token out of range
        with self.assertRaises(ValueError):
            self.model.logits([0, 1, 2, -1])
        with self.assertRaises(ValueError):
            self.model.logits([0, 1, 2, True])  # type: ignore[list-item]

    def test_deterministic_init(self):
        a = TinyLM(8, d_model=4, context_len=4, seed=42)
        b = TinyLM(8, d_model=4, context_len=4, seed=42)
        self.assertEqual(a.get_params(), b.get_params())
        c = TinyLM(8, d_model=4, context_len=4, seed=43)
        self.assertNotEqual(a.get_params(), c.get_params())

    def test_loss_and_grads_validation(self):
        with self.assertRaises(ValueError):
            self.model.loss_and_grads([], [])
        with self.assertRaises(ValueError):
            self.model.loss_and_grads([[0, 1, 2, 3]], [])
        with self.assertRaises(ValueError):
            self.model.loss_and_grads([[0, 1, 2, 3]], [8])
        with self.assertRaises(ValueError):
            self.model.loss_and_grads([[0, 1, 2, 3]], [False])  # type: ignore[list-item]

    def test_loss_matches_softmax_cross_entropy_of_logits(self):
        contexts = [[0, 1, 2, 3], [4, 4, 5, 6]]
        targets = [4, 0]
        loss, _ = self.model.loss_and_grads(contexts, targets)
        logits = [self.model.logits(c) for c in contexts]
        expected, _ = softmax_cross_entropy(logits, targets)
        self.assertAlmostEqual(loss, expected, places=12)

    def test_grad_finite_difference_subset(self):
        contexts = [[0, 1, 2, 3], [3, 3, 5, 6]]
        targets = [4, 0]
        _, grads = self.model.loss_and_grads(contexts, targets)
        params = self.model.get_params()
        self.assertEqual(len(grads), len(params))
        # Sample indices across all three blocks (E, W, b), incl. repeats (E[3] at 12..15).
        indices = [0, 1, 5, 12, 13, 14, 15, 20, 31, 32, 40, 63, 64, 65, 71]
        eps = 1e-5
        for idx in indices:
            if idx >= len(params):
                continue
            orig = params[idx]
            plus = list(params); plus[idx] = orig + eps
            minus = list(params); minus[idx] = orig - eps
            self.model.set_params(plus)
            lp, _ = self.model.loss_and_grads(contexts, targets)
            self.model.set_params(minus)
            lm, _ = self.model.loss_and_grads(contexts, targets)
            self.model.set_params(params)
            numeric = (lp - lm) / (2 * eps)
            self.assertAlmostEqual(
                grads[idx], numeric, delta=1e-4,
                msg=f"param {idx}: analytic {grads[idx]} vs numeric {numeric}",
            )

    def test_init_validation(self):
        with self.assertRaises(ValueError):
            TinyLM(0)
        with self.assertRaises(ValueError):
            TinyLM(8, d_model=0)
        with self.assertRaises(ValueError):
            TinyLM(8, context_len=0)


def _overfit_data():
    seq = [i % 8 for i in range(24)]
    return [(seq[i:i + 4], seq[i + 4]) for i in range(len(seq) - 4)]


class TestTrainerAndOverfit(unittest.TestCase):
    def test_train_step_uses_schedule_and_updates(self):
        model = TinyLM(8, d_model=8, context_len=4, seed=0)
        opt = AdamW(lr=0.05, weight_decay=0.0)
        sched = CosineSchedule(0.05, 0.001, warmup_steps=2, total_steps=100)
        trainer = Trainer(model, opt, sched, max_grad_norm=1.0)
        before = model.get_params()
        loss = trainer.train_step([[0, 1, 2, 3]], [4], step=1)
        self.assertTrue(math.isfinite(loss))
        self.assertNotEqual(model.get_params(), before)
        self.assertEqual(opt.t, 1)

    def test_train_history_length_and_determinism(self):
        def run():
            model = TinyLM(8, d_model=8, context_len=4, seed=0)
            opt = AdamW(lr=0.05, weight_decay=0.0)
            sched = CosineSchedule(0.05, 0.001, 2, 200)
            return Trainer(model, opt, sched).train(
                _overfit_data(), epochs=3, batch_size=8, seed=0
            )

        h1, h2 = run(), run()
        self.assertEqual(len(h1), 3)
        self.assertEqual(h1, h2)  # fully deterministic

    def test_train_validation(self):
        model = TinyLM(8, d_model=4, context_len=4, seed=0)
        trainer = Trainer(model, AdamW(), CosineSchedule(0.1, 0.0, 0, 10))
        with self.assertRaises(ValueError):
            trainer.train(_overfit_data(), epochs=1, batch_size=0)
        with self.assertRaises(ValueError):
            trainer.train([], epochs=1)
        self.assertEqual(trainer.train(_overfit_data(), epochs=0), [])

    def test_overfit_repeating_sequence(self):
        data = _overfit_data()
        model = TinyLM(vocab_size=8, d_model=16, context_len=4, seed=0)
        total_steps = 40 * ((len(data) + 7) // 8)
        sched = CosineSchedule(lr_max=0.05, lr_min=0.001, warmup_steps=5,
                               total_steps=total_steps)
        trainer = Trainer(model, AdamW(lr=0.05, weight_decay=0.0), sched,
                          max_grad_norm=1.0)
        history = trainer.train(data, epochs=40, batch_size=8, seed=0)
        self.assertEqual(len(history), 40)
        self.assertLess(history[-1], 0.5 * history[0])
        self.assertLess(history[-1], 0.2)

    def test_uneven_batch_weighted_epoch_loss(self):
        data = [([0, 1, 2, 3], 4), ([1, 2, 3, 4], 5), ([2, 3, 4, 5], 6), ([3, 4, 5, 6], 7), ([4, 5, 6, 7], 0)]
        # Compute exact expected loss on the two batches (4 items + 1 item) using a reference trainer
        m_ref = TinyLM(8, d_model=4, context_len=4, seed=2)
        t_ref = Trainer(m_ref, AdamW(lr=0.05), CosineSchedule(0.05, 0.001, 1, 10))
        import random as _random
        shuffled = list(data)
        _random.Random(99).shuffle(shuffled)
        b1 = shuffled[:4]
        b2 = shuffled[4:]
        l1 = t_ref.train_step([c for c, _ in b1], [y for _, y in b1], step=0)
        l2 = t_ref.train_step([c for c, _ in b2], [y for _, y in b2], step=1)
        expected_weighted = (4 * l1 + 1 * l2) / 5.0
        unweighted = (l1 + l2) / 2.0
        self.assertNotAlmostEqual(expected_weighted, unweighted, places=6)

        m = TinyLM(8, d_model=4, context_len=4, seed=2)
        trainer = Trainer(m, AdamW(lr=0.05), CosineSchedule(0.05, 0.001, 1, 10))
        history = trainer.train(data, epochs=1, batch_size=4, seed=99)
        self.assertAlmostEqual(history[0], expected_weighted, places=12)


class TestCheckpoint(unittest.TestCase):
    def test_roundtrip_params_optimizer_step(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "nested" / "ckpt.json"
            model = TinyLM(8, d_model=4, context_len=4, seed=3)
            opt = AdamW(lr=0.03, weight_decay=0.02)
            params = model.get_params()
            opt.step(params, [0.1] * len(params))
            model.set_params(params)
            save_checkpoint(path, model, opt, step=17)
            self.assertTrue(path.exists())

            raw = json.loads(path.read_text())
            self.assertEqual(raw["vocab_size"], 8)
            self.assertEqual(raw["d_model"], 4)
            self.assertEqual(raw["context_len"], 4)
            self.assertEqual(raw["step"], 17)
            self.assertIsNotNone(raw["optimizer"])

            model2 = TinyLM(8, d_model=4, context_len=4, seed=99)
            opt2 = AdamW(lr=1.0)
            step = load_checkpoint(path, model2, opt2)
            self.assertEqual(step, 17)
            self.assertEqual(model2.get_params(), model.get_params())
            self.assertEqual(opt2.m, opt.m)
            self.assertEqual(opt2.v, opt.v)
            self.assertEqual(opt2.t, opt.t)

    def test_roundtrip_without_optimizer(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ckpt.json"
            model = TinyLM(6, d_model=4, context_len=3, seed=1)
            save_checkpoint(path, model, None, step=5)
            raw = json.loads(path.read_text())
            self.assertIsNone(raw["optimizer"])
            model2 = TinyLM(6, d_model=4, context_len=3, seed=7)
            self.assertEqual(load_checkpoint(path, model2), 5)
            self.assertEqual(model2.get_params(), model.get_params())

    def test_wrong_size_params_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ckpt.json"
            model = TinyLM(8, d_model=4, context_len=4, seed=0)
            save_checkpoint(path, model, None, step=0)
            raw = json.loads(path.read_text())
            raw["params"] = raw["params"][:-1]  # truncate one param
            path.write_text(json.dumps(raw))
            with self.assertRaises(ValueError):
                load_checkpoint(path, TinyLM(8, d_model=4, context_len=4, seed=0))

    def test_arch_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ckpt.json"
            save_checkpoint(path, TinyLM(8, d_model=4, context_len=4, seed=0))
            with self.assertRaises(ValueError):
                load_checkpoint(path, TinyLM(9, d_model=4, context_len=4, seed=0))

    def test_missing_file_propagates(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                load_checkpoint(Path(td) / "nope.json", TinyLM(4))


class TestErrorPathsIntegration(unittest.TestCase):
    def test_optimizer_invalid_ctor_args(self):
        with self.assertRaises(ValueError):
            AdamW(betas=(0.9,))  # type: ignore[arg-type]

    def test_trainer_invalid_clip(self):
        model = TinyLM(4, d_model=2, context_len=2)
        with self.assertRaises(ValueError):
            Trainer(model, AdamW(), CosineSchedule(0.1, 0.0, 0, 10),
                    max_grad_norm=0.0)


if __name__ == "__main__":
    unittest.main()
