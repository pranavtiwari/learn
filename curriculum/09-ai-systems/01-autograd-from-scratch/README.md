# Lesson 09-01: Autograd Engine from Scratch

**Track:** `09-ai-systems` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min

---

## 1. Why This Matters

Modern deep learning frameworks (PyTorch, JAX, TensorFlow) often feel like opaque compilers, yet their differentiation core is remarkably small: **reverse-mode automatic differentiation (autograd)** over a dynamic directed acyclic graph (DAG). Contrast the three ways to differentiate a scalar loss $L(\theta)$ with respect to $P$ parameters $\theta \in \mathbb{R}^P$:

- **Finite differences** approximate $\frac{\partial L}{\partial \theta_i} \approx \frac{L(\theta + \epsilon e_i) - L(\theta - \epsilon e_i)}{2\epsilon}$. This requires $O(P)$ forward passes per step (intractable for millions of weights) and trades truncation error against floating-point cancellation.
- **Symbolic differentiation** transforms closed-form expressions algebraically before evaluation, causing exponential "expression swell" on deep compositions and failing across Python control flow.
- **Reverse-mode AD** records primitive operations during a single forward pass and walks the DAG backward once, computing exact gradients for **all $P$ parameters simultaneously** in $O(1)$ graph traversals.

Treating autograd as magic causes subtle bugs in production: forgetting `zero_grad()` accumulates stale gradients across steps; overwriting `.grad =` instead of `.grad +=` drops gradients on skip connections or tied weights; and mutating buffers in place corrupts values captured for backprop. Building a scalar `Value` engine (`micrograd`-style) builds lasting intuition because tensor frameworks simply vectorize these exact graph invariants over contiguous arrays.

---

## 2. Core Mental Model

### Dynamic Computation Graphs (`Value`)

Every scalar in a differentiable expression is wrapped in a `Value` node:

```text
Value(data, _children, _op)
├── data      : float                  # forward scalar result
├── grad      : float = 0.0            # d(loss)/d(this node), accumulated in backward()
├── _prev     : set[Value]             # immediate input operand nodes (DAG edges)
├── _op       : str                    # debugging tag ("+", "*", "**", "tanh", "relu")
└── _backward : Callable[[], None]     # local chain-rule closure updating _prev grads
```

Evaluating `c = a * b` computes `c.data = a.data * b.data`, creates `Value(c.data, (a, b), "*")`, and binds `c._backward` to propagate `c.grad` back into `a.grad` and `b.grad`. Plain Python `int`/`float` operands (`a + 2.0`, `3 * a`) are wrapped into `Value(other)` nodes automatically. Derived operators in the starter (`__neg__`, `__radd__`, `__sub__`, `__rsub__`, `__rmul__`, `__truediv__`, `__rtruediv__`) compose directly from `+`, `*`, and `** -1`.

### Local Derivatives & the Chain Rule

By the multivariable chain rule, any node $u$ receives gradient contributions from every downstream node $c$ that consumes it:

$$\frac{\partial L}{\partial u} = \sum_{c : u \in c.\text{\_prev}} \frac{\partial L}{\partial c} \cdot \frac{\partial c}{\partial u}$$

When `c._backward()` runs, `out.grad` holds $\frac{\partial L}{\partial c}$, so each primitive multiplies `out.grad` by its **local partial derivative**:

| Operation | Forward | Local Derivative(s) | Backward Accumulation |
| :--- | :--- | :--- | :--- |
| $c = a + b$ | $a + b$ | $\frac{\partial c}{\partial a} = 1,\; \frac{\partial c}{\partial b} = 1$ | `a.grad += 1.0 * out.grad`; `b.grad += 1.0 * out.grad` |
| $c = a \cdot b$ | $a \cdot b$ | $\frac{\partial c}{\partial a} = b,\; \frac{\partial c}{\partial b} = a$ | `a.grad += b.data * out.grad`; `b.grad += a.data * out.grad` |
| $c = a^k$ ($k \in \mathbb{R}$) | $a^k$ | $\frac{\partial c}{\partial a} = k \cdot a^{k-1}$ | `a.grad += (k * (a.data ** (k - 1))) * out.grad` |
| $c = \tanh(a)$ | $\tanh(a)$ | $\frac{\partial c}{\partial a} = 1 - \tanh(a)^2$ | `a.grad += (1.0 - t * t) * out.grad` |
| $c = \text{ReLU}(a)$ | $\max(0, a)$ | $1$ if $a > 0$ else $0$ | `a.grad += (1.0 if out.data > 0 else 0.0) * out.grad` |

### Worked Trace: Fan-Out DAG & Topological Backprop

Consider `x = Value(3.0)` and `y = x + x + x * x` ($y(x) = 2x + x^2$, so $\frac{dy}{dx}\big|_{x=3} = 2 + 2(3) = 8.0$):

```text
   x (3.0) ──┬───────────► n1 = x + x (6.0) ──┐
             │                                ├──► y = n1 + n2 (15.0)
             └───────────► n2 = x * x (9.0) ──┘
```

Calling `y.backward()` runs two steps:

1. **DFS Post-Order Topological Sort:** Traverse unvisited `_prev` children recursively and append each node *after* its inputs: `topo = [x, n1, n2, y]`.
2. **Reverse Pass (`+=` Accumulation):** Seed `y.grad = 1.0`, then walk `reversed(topo)`:
   - `y._backward()`: `n1.grad += 1.0` (`1.0`), `n2.grad += 1.0` (`1.0`).
   - `n2._backward()` (`x * x`): even though `n2._prev` is `{x}` (deduplicated by `set`), its closure holds both operand references (`self` and `other`), adding `3.0 * 1.0` twice so `x.grad` becomes `6.0`.
   - `n1._backward()` (`x + x`): adds `1.0 * 1.0` twice, yielding `x.grad = 8.0`.
   - `x._backward()`: leaf no-op.

Both rules are mandatory: without topological ordering, `n1` could propagate incomplete gradients; without `+=`, `n1` would overwrite `n2`'s contribution.

### From Scalars to `Neuron`, `Layer`, and `MLP`

- **`Neuron(nin, nonlin=True)`** holds weights `w` (`uniform(-1, 1)`) and bias `b = Value(0.0)`, computing `act = sum((wi * xi for wi, xi in zip(self.w, x)), self.b)` and applying `.tanh()` when `nonlin=True`.
- **`Layer(nin, nout, nonlin=True)`** evaluates `nout` neurons; if `len(outs) == 1`, it returns `outs[0]` directly rather than a 1-element list so scalar losses compose naturally.
- **`MLP(nin, nouts)`** chains `Layer`s across `[nin] + nouts` with `nonlin=True` on hidden layers and `nonlin=False` on the output layer. Calling `model.zero_grad()` resets `.grad = 0.0` before each `loss.backward()`.

### Failure Modes & Edge Cases

- **Gradient overwrite (`=` instead of `+=`):** Silently loses gradients on reused variables (`x + x`, `x * x`, residual skips).
- **Forgetting `zero_grad()`:** Accumulates previous step gradients into the current step.
- **Unwrapped scalar constants:** Failing to wrap `int`/`float` operands as `Value(other)` breaks `a + 1.0` or `2 * a`.
- **Non-constant `__pow__` exponent & dead ReLU:** `__pow__` supports scalar `int | float` exponents only; `relu()` zeroes gradients whenever `data <= 0`.
- **Missing visited set in topological sort:** Re-visiting shared DAG nodes evaluates exponential paths and double-counts gradients.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 09-01
```

Open `work/09-01/autograd.py` and implement (leaving pre-wired derived operators, `parameters()`, and `zero_grad()` intact):

1. **`Value`:** `__add__`, `__mul__`, `__pow__` (scalar `float | int`), `tanh()`, `relu()`, and `backward()` (DFS post-order topological sort + reverse pass with `self.grad = 1.0`).
2. **`Neuron.__call__(self, x)`:** weighted dot product plus `self.b`, passing through `.tanh()` when `self.nonlin` is true.
3. **`Layer.__call__(self, x)`:** evaluate all neurons; return `outs[0]` when `len(outs) == 1`, else `outs`.
4. **`MLP.__call__(self, x)`:** thread `x` sequentially through `self.layers`.

Run the automated test suite (finite-difference gradient checks on a fan-out DAG + training an `MLP` on non-linear XOR):
```bash
./learn test 09-01
```

---

## 4. Further Reading
- Andrej Karpathy, *The spelled-out intro to neural networks and backpropagation: building micrograd* — line-by-line companion to this engine.
- Atilim Gunes Baydin, Barak A. Pearlmutter, Alexey Andreyevich Radul & Jeffrey Mark Siskind, *Automatic Differentiation in Machine Learning: a Survey* (JMLR 2018).
- [Paper Distillation: Floating-Point Arithmetic](../../../papers/floating-point-arithmetic.md) — why finite differences break down at extreme $\epsilon$ while analytic AD stays exact.
- [Paper Distillation: Deep Residual Learning (ResNet)](../../../papers/resnet.md) — residual skip connections rely directly on additive fan-out gradients (`+=`).
