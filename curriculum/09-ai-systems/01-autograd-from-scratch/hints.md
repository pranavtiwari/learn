# Hints for 09-01: Autograd Engine from Scratch

## Level 1 — Wrapping Constants & Derived Operations
When someone writes `a + 2.0` or `2.0 * a`, wrap non-`Value` operands automatically:
```python
other = other if isinstance(other, Value) else Value(other)
```
Once `__add__`, `__mul__`, and `__pow__` work, you get subtraction, negation, and division for free:
- `-self` → `self * -1`
- `self - other` → `self + (-other)`
- `self / other` → `self * (other ** -1)`
- `__radd__` → `self + other`, `__rmul__` → `self * other`, `__rsub__` → `(-self) + other`, `__rtruediv__` → `other * (self ** -1)`

## Level 2 — Reverse-Mode Backprop & Topological Sort
```python
topo: list[Value] = []
visited: set[Value] = set()

def build_topo(v: Value) -> None:
    if v not in visited:
        visited.add(v)
        for child in v._prev:
            build_topo(child)
        topo.append(v)

build_topo(self)
self.grad = 1.0
for node in reversed(topo):
    node._backward()
```
Remember: `Value` must remain hashable by object identity (don't override `__eq__` without preserving identity `__hash__`).

## Level 3 — Neuron, Layer & MLP
- `Neuron.__call__(x)`: compute `act = sum((wi * xi for wi, xi in zip(self.w, x)), self.b)` and return `act.tanh()` if `self.nonlin` else `act`.
- `Layer.__call__(x)`: return `[n(x) for n in self.neurons]` (or the single `Value` if `len(outs) == 1`).
- `MLP(nin, nouts)`: build layers for sizes `[nin] + nouts`. Use `nonlin=(i != len(nouts) - 1)` so hidden layers have `tanh` non-linearity and the final output layer is linear!
