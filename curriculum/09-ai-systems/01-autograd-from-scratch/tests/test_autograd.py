import unittest

from autograd import MLP, Value


def numerical_grad(fn, vals: list[float], idx: int, eps: float = 1e-6) -> float:
    plus = list(vals)
    minus = list(vals)
    plus[idx] += eps
    minus[idx] -= eps
    return (fn(plus) - fn(minus)) / (2 * eps)


class TestAutograd(unittest.TestCase):
    def test_gradient_check_complex_expression_with_fanout(self) -> None:
        # Tests +, *, -, /, **, tanh, relu, AND gradient accumulation when variables are reused
        def expr(xs: list[float]) -> Value:
            a, b, c = Value(xs[0]), Value(xs[1]), Value(xs[2])
            d = a * b + a ** 3
            e = (d - c).tanh()
            f = (e + a * c).relu()
            g = f / (b + 3.0) + (a * a)
            return g

        inputs = [2.0, -1.5, 0.7]
        a, b, c = Value(inputs[0]), Value(inputs[1]), Value(inputs[2])
        d = a * b + a ** 3
        e = (d - c).tanh()
        f = (e + a * c).relu()
        out = f / (b + 3.0) + (a * a)
        out.backward()

        for idx, node in enumerate([a, b, c]):
            expected = numerical_grad(lambda xs: expr(xs).data, inputs, idx)
            self.assertAlmostEqual(
                node.grad,
                expected,
                places=5,
                msg=f"Gradient mismatch for input {idx}: got {node.grad}, expected {expected}",
            )

    def test_shared_node_accumulation(self) -> None:
        x = Value(3.0)
        y = x + x + x * x  # dy/dx = 1 + 1 + 2x = 8
        y.backward()
        self.assertAlmostEqual(x.grad, 8.0, places=6)

    def test_relu_negative_gradient_is_zero(self) -> None:
        x = Value(-2.5)
        y = x.relu()
        y.backward()
        self.assertEqual(y.data, 0.0)
        self.assertEqual(x.grad, 0.0)

    def test_mlp_learns_xor(self) -> None:
        # Classic non-linear XOR dataset: impossible for a linear model, requires hidden layer + backprop
        xs = [
            [-1.0, -1.0],
            [-1.0, 1.0],
            [1.0, -1.0],
            [1.0, 1.0],
        ]
        ys = [-1.0, 1.0, 1.0, -1.0]

        model = MLP(2, [4, 4, 1], seed=1337)
        lr = 0.05
        final_loss = 999.0

        for _ in range(250):
            preds = [model(x) for x in xs]
            loss = sum((p - y) ** 2 for p, y in zip(preds, ys))  # type: ignore[operator]
            model.zero_grad()
            loss.backward()  # type: ignore[union-attr]
            for p in model.parameters():
                p.data -= lr * p.grad
            final_loss = loss.data  # type: ignore[union-attr]

        self.assertLess(final_loss, 0.05, f"MLP failed to converge on XOR; final_loss={final_loss}")
        for x, y in zip(xs, ys):
            pred = model(x)
            assert isinstance(pred, Value)
            self.assertEqual(
                1 if pred.data > 0 else -1,
                int(y),
                f"Wrong sign for {x}: pred={pred.data:.3f}, target={y}",
            )


if __name__ == "__main__":
    unittest.main()
