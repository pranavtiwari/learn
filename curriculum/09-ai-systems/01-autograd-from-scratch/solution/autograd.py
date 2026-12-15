"""Lesson 09-01 Reference Solution: Reverse-Mode Autograd Engine & MLP."""

from __future__ import annotations

import math
import random
from typing import Callable, Iterable


class Value:
    """A scalar value participating in a dynamic computation graph."""

    def __init__(
        self,
        data: float,
        _children: Iterable[Value] = (),
        _op: str = "",
    ) -> None:
        self.data: float = float(data)
        self.grad: float = 0.0
        self._backward: Callable[[], None] = lambda: None
        self._prev: set[Value] = set(_children)
        self._op: str = _op

    def __repr__(self) -> str:
        return f"Value(data={self.data:.4f}, grad={self.grad:.4f})"

    def __add__(self, other: Value | float | int) -> Value:
        other_v = other if isinstance(other, Value) else Value(other)
        out = Value(self.data + other_v.data, (self, other_v), "+")

        def _backward() -> None:
            self.grad += out.grad
            other_v.grad += out.grad

        out._backward = _backward
        return out

    def __mul__(self, other: Value | float | int) -> Value:
        other_v = other if isinstance(other, Value) else Value(other)
        out = Value(self.data * other_v.data, (self, other_v), "*")

        def _backward() -> None:
            self.grad += other_v.data * out.grad
            other_v.grad += self.data * out.grad

        out._backward = _backward
        return out

    def __pow__(self, other: float | int) -> Value:
        if not isinstance(other, (int, float)):
            raise TypeError("Only int/float exponents are supported")
        out = Value(self.data ** other, (self,), f"**{other}")

        def _backward() -> None:
            self.grad += (other * (self.data ** (other - 1))) * out.grad

        out._backward = _backward
        return out

    def tanh(self) -> Value:
        t = math.tanh(self.data)
        out = Value(t, (self,), "tanh")

        def _backward() -> None:
            self.grad += (1.0 - t * t) * out.grad

        out._backward = _backward
        return out

    def relu(self) -> Value:
        out = Value(self.data if self.data > 0.0 else 0.0, (self,), "relu")

        def _backward() -> None:
            self.grad += (1.0 if self.data > 0.0 else 0.0) * out.grad

        out._backward = _backward
        return out

    def backward(self) -> None:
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

    def __neg__(self) -> Value:
        return self * -1

    def __radd__(self, other: Value | float | int) -> Value:
        return self + other

    def __sub__(self, other: Value | float | int) -> Value:
        return self + (-other)

    def __rsub__(self, other: Value | float | int) -> Value:
        return Value(other) + (-self)

    def __rmul__(self, other: Value | float | int) -> Value:
        return self * other

    def __truediv__(self, other: Value | float | int) -> Value:
        return self * (other ** -1)

    def __rtruediv__(self, other: Value | float | int) -> Value:
        return Value(other) * (self ** -1)


class Neuron:
    def __init__(self, nin: int, nonlin: bool = True, rng: random.Random | None = None) -> None:
        r = rng or random
        self.w = [Value(r.uniform(-1, 1)) for _ in range(nin)]
        self.b = Value(0.0)
        self.nonlin = nonlin

    def __call__(self, x: list[Value | float]) -> Value:
        act = sum((wi * xi for wi, xi in zip(self.w, x)), self.b)
        return act.tanh() if self.nonlin else act

    def parameters(self) -> list[Value]:
        return self.w + [self.b]


class Layer:
    def __init__(self, nin: int, nout: int, nonlin: bool = True, rng: random.Random | None = None) -> None:
        self.neurons = [Neuron(nin, nonlin=nonlin, rng=rng) for _ in range(nout)]

    def __call__(self, x: list[Value | float]) -> list[Value] | Value:
        outs = [n(x) for n in self.neurons]
        return outs[0] if len(outs) == 1 else outs

    def parameters(self) -> list[Value]:
        return [p for n in self.neurons for p in n.parameters()]


class MLP:
    def __init__(self, nin: int, nouts: list[int], seed: int | None = None) -> None:
        rng = random.Random(seed) if seed is not None else random.Random()
        sizes = [nin] + nouts
        self.layers = [
            Layer(sizes[i], sizes[i + 1], nonlin=(i != len(nouts) - 1), rng=rng)
            for i in range(len(nouts))
        ]

    def __call__(self, x: list[Value | float]) -> list[Value] | Value:
        cur: list[Value | float] | Value = x
        for layer in self.layers:
            assert isinstance(cur, list)
            cur = layer(cur)
        return cur

    def parameters(self) -> list[Value]:
        return [p for layer in self.layers for p in layer.parameters()]

    def zero_grad(self) -> None:
        for p in self.parameters():
            p.grad = 0.0
