"""Incident Lab inc-01 Reference Fix: Resilient Payment Gateway Client."""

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


def _is_retryable(exc: Exception) -> bool:
    return isinstance(exc, (ServerError, TimeoutError, ConnectionError))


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
        self._max_attempts = max(1, max_attempts)
        self._base_delay = base_delay
        self._max_delay = max_delay
        self._failure_threshold = max(1, failure_threshold)
        self._recovery_timeout = recovery_timeout
        self._clock = clock or time.monotonic
        self._sleep = sleep_fn or time.sleep
        self._rng = rng or random.Random()

        self._consecutive_failures = 0
        self._opened_at: float | None = None

    def _is_circuit_open(self) -> bool:
        if self._opened_at is None:
            return False
        if (self._clock() - self._opened_at) >= self._recovery_timeout:
            # Cooldown elapsed: allow a half-open probe
            return False
        return True

    def _record_success(self) -> None:
        self._consecutive_failures = 0
        self._opened_at = None

    def _record_transient_failure(self) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._failure_threshold:
            self._opened_at = self._clock()

    def _compute_backoff(self, attempt: int) -> float:
        exp = min(self._max_delay, self._base_delay * (2 ** attempt))
        # Equal jitter: guarantees progressive backoff growth while spreading callers
        return 0.5 * exp + self._rng.uniform(0.0, 0.5 * exp)

    def call(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self._is_circuit_open():
            raise CircuitOpenError("circuit breaker is open")

        last_exc: Exception | None = None
        for attempt in range(self._max_attempts):
            if attempt > 0 and self._is_circuit_open():
                raise CircuitOpenError("circuit breaker opened during retries")
            try:
                resp = self._transport(payload)
                self._record_success()
                return resp
            except ClientError:
                # 4xx errors are caller bugs, not downstream health failures
                raise
            except Exception as exc:
                if not _is_retryable(exc):
                    raise
                last_exc = exc
                self._record_transient_failure()
                if attempt + 1 < self._max_attempts:
                    if self._is_circuit_open():
                        raise CircuitOpenError("circuit breaker opened") from exc
                    self._sleep(self._compute_backoff(attempt))

        assert last_exc is not None
        raise last_exc
