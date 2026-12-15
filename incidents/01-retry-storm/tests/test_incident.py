import random
import unittest
from typing import Any

from client import CircuitOpenError, ClientError, ResilientClient, ServerError


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class TestRetryStormIncident(unittest.TestCase):
    def test_never_retries_4xx_client_errors(self) -> None:
        calls = 0

        def transport(_payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            raise ClientError(400, "invalid card number")

        clk = FakeClock()
        c = ResilientClient(transport, max_attempts=5, clock=clk, sleep_fn=clk.sleep)
        with self.assertRaises(ClientError):
            c.call({"amount": 100})

        self.assertEqual(calls, 1, "4xx errors must NOT be retried")
        self.assertEqual(clk.sleeps, [])

    def test_exponential_backoff_with_jitter_recovers_transient_503(self) -> None:
        attempts = 0

        def flaky_transport(_payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal attempts
            attempts += 1
            if attempts < 4:
                raise ServerError(503, "overloaded")
            return {"ok": True}

        clk1 = FakeClock()
        c1 = ResilientClient(
            flaky_transport,
            max_attempts=4,
            base_delay=0.1,
            max_delay=1.0,
            failure_threshold=10,
            clock=clk1,
            sleep_fn=clk1.sleep,
            rng=random.Random(1),
        )
        res = c1.call({"id": 1})
        self.assertEqual(res, {"ok": True})
        self.assertEqual(attempts, 4)
        self.assertEqual(len(clk1.sleeps), 3)
        # Delays must be bounded by max_delay and show non-trivial growth
        for d in clk1.sleeps:
            self.assertGreater(d, 0.0)
            self.assertLessEqual(d, 1.0)
        self.assertGreater(clk1.sleeps[2], clk1.sleeps[0])

        # Second caller with different RNG seed should get jittered (different) delays
        attempts = 0
        clk2 = FakeClock()
        c2 = ResilientClient(
            flaky_transport,
            max_attempts=4,
            base_delay=0.1,
            max_delay=1.0,
            failure_threshold=10,
            clock=clk2,
            sleep_fn=clk2.sleep,
            rng=random.Random(99),
        )
        c2.call({"id": 2})
        self.assertNotEqual(clk1.sleeps, clk2.sleeps, "backoff must include random jitter")

    def test_circuit_breaker_stops_retry_storm_and_recovers(self) -> None:
        server_down = True
        server_hits = 0

        def gateway(_payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal server_hits
            server_hits += 1
            if server_down:
                raise ServerError(503, "gateway brownout")
            return {"status": "charged"}

        clk = FakeClock()
        c = ResilientClient(
            gateway,
            max_attempts=4,
            base_delay=0.05,
            max_delay=0.5,
            failure_threshold=4,
            recovery_timeout=10.0,
            clock=clk,
            sleep_fn=clk.sleep,
            rng=random.Random(7),
        )

        # Simulate 30 incoming requests during an outage
        for i in range(30):
            try:
                c.call({"req": i})
            except (ServerError, CircuitOpenError):
                pass

        # Without a circuit breaker, 30 * 4 = 120 hits hit the server.
        # With a circuit breaker (threshold=4), total server hits must be drastically lower (< 30%).
        self.assertLessEqual(
            server_hits,
            8,
            f"Retry storm detected! Server took {server_hits} hits across 30 requests during outage.",
        )

        # Even after cooldown elapses, if server is still down, breaker re-opens after probe
        clk.now += 11.0
        with self.assertRaises((ServerError, CircuitOpenError)):
            c.call({"req": "probe-fail"})
        hits_after_probe = server_hits
        with self.assertRaises(CircuitOpenError):
            c.call({"req": "should-short-circuit"})
        self.assertEqual(server_hits, hits_after_probe)

        # Once gateway recovers and cooldown passes, half-open probe closes the breaker
        server_down = False
        clk.now += 11.0
        self.assertEqual(c.call({"req": "recover"}), {"status": "charged"})
        self.assertEqual(c.call({"req": "healthy"}), {"status": "charged"})


if __name__ == "__main__":
    unittest.main()
