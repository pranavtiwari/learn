# Lesson 09-01: Autograd Engine from Scratch

**Track:** `09-ai-systems` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min

---

## 1. Why This Matters

Modern AI frameworks (PyTorch, JAX, TensorFlow) feel like magic, yet their beating heart is surprisingly small: **reverse-mode automatic differentiation (autograd)** over a dynamic computation graph.

As Andrej Karpathy demonstrated with `micrograd`, ~100 lines of clean Python are enough to build the exact same backpropagation engine used to train frontier neural networks—just operating on scalars instead of GPU tensors.

---

## 2. Core Mental Model

### The Computation Graph
Wrap every scalar number in a `Value(data)` node. Whenever you perform an operation like `c = a * b`, you create a new `Value` that remembers:
1. Its value: `c.data = a.data * b.data`
2. Its parents (inputs): `c._prev = {a, b}`
3. A local closure `c._backward()` that applies the **chain rule** to propagate `c.grad` back into `a.grad` and `b.grad`:
   - For $c = a + b$: $\frac{\partial c}{\partial a} = 1$, $\frac{\partial c}{\partial b} = 1$
   - For $c = a \cdot b$: $\frac{\partial c}{\partial a} = b$, $\frac{\partial c}{\partial b} = a$
   - For $c = a^k$ (constant $k$): $\frac{\partial c}{\partial a} = k \cdot a^{k-1}$
   - For $c = \tanh(a)$: $\frac{\partial c}{\partial a} = 1 - \tanh(a)^2 = 1 - c^2$
   - For $c = \text{ReLU}(a) = \max(0, a)$: $\frac{\partial c}{\partial a} = 1 \text{ if } a > 0 \text{ else } 0$

### Two Subtle Rules That Trip Everyone Up
1. **Always accumulate gradients with `+=`, never `=`!**
   If the same `Value` `x` is used twice (e.g., `y = x + x` or `y = x * x`), multivariate calculus requires summing the gradients from every path. Overwriting with `=` silently drops gradients!
2. **Topological Sort Before Backprop!**
   You cannot call `node._backward()` until *all* downstream nodes that depend on `node` have finished propagating their gradients into `node.grad`. Run a DFS post-order topological sort starting at the loss node, set `loss.grad = 1.0`, and call `node._backward()` in **reversed** topological order.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 09-01
```

Open `work/09-01/autograd.py` and implement:
1. `Value` with:
   - `__add__`, `__radd__`, `__mul__`, `__rmul__`, `__pow__`, `__neg__`, `__sub__`, `__rsub__`, `__truediv__`, `__rtruediv__`
   - `tanh()`, `relu()`
   - `backward()` (topological sort + reverse pass)
2. A minimal neural network API built on `Value`:
   - `Neuron(nin, nonlin=True)`
   - `Layer(nin, nout, nonlin=True)`
   - `MLP(nin, nouts)` with `parameters()` and `zero_grad()`

Run the automated test suite (which checks your analytical gradients against numerical finite differences and trains your MLP on a non-linear XOR problem!):
```bash
./learn test 09-01
```

---

## 4. Further Reading
- Andrej Karpathy, *The spelled-out intro to neural networks and backpropagation: building micrograd*
- Baydin et al., *Automatic Differentiation in Machine Learning: a Survey*
