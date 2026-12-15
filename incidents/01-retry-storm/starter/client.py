"""Incident Lab inc-01 (Broken Production Code): Payment Gateway Client."""

from __future__ import annotations

import random
import time
from typing import Any, Callable


class ClientError(Exception):
    """Non-retryable 4xx error."""

    def __init__(self, status: int, message: str = "client error") -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


class ServerError(Exception):
    """Retryable 5xx error."""

    def __init__(self, status: int = 503, message: str = "service unavailable") -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


class CircuitOpenError(Exception):
    """Raised when the circuit breaker is open and short-circuiting calls."""


class ResilientClient:
    def __init__(
        self,
        transport: Callable[[dict[str, Any]], dict[str, Any]],
        max_attempts: int = 4,
        base_delay: float = 0.05,
        max_delay: float = 1.0,
        failure_threshold: int = 5,
        recovery_timeout: float = 5.0,
        clock: Callable[[], float] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._transport = transport
        self._max_attempts = max_attempts
        self._base_delay = base_delay
        self._max_delay = max_delay
        self._failure_threshold = failure_threshold
        self._recovery_timeout = recovery_timeout
        self._clock = clock or time.monotonic
        self._sleep = sleep_fn or time.sleep
        self._rng = rng or random.Random()

    def call(self, payload: dict[str, Any]) -> dict[str, Any]:
        # BUG 1: Retries ALL exceptions (including 4xx ClientError!)
        # BUG 2: Zero exponential backoff and zero jitter (tight retry storm)
        # BUG 3: No circuit breaker to shed load during sustained outages
        last_exc: Exception | None = None
        for _ in range(self._max_attempts):
            try:
                return self._transport(payload)
            except Exception as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc
