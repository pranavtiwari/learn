# Incident Lab `inc-01`: Cascading Retry Storm on Payment Gateway

**Severity:** SEV-1 | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 45 min

---

## PagerDuty Alert

```text
[FIRING:1] PaymentGatewayHigh503Rate (checkout-api -> payment-gw)
Time:        14:02 UTC
Symptoms:
  - payment-gw experienced a 15-second brownout (CPU spike -> 503s).
  - Even AFTER payment-gw recovered, request rate remained 5x normal and kept knocking it back over!
  -checkout-api p99 latency jumped from 25 ms -> 4,800 ms.
  - Logs show hundreds of retries for HTTP 400 Bad Request (invalid card) errors too!
```

---

## Your Investigation & Mission

Start the incident lab:
```bash
./learn incident start inc-01
```

Inspect `work/incidents/inc-01/client.py`. Right now `ResilientClient.call()` is already "working" in happy-path manual tests—but in production it causes a **cascading retry storm**:
1. **It retries non-retryable `4xx` client errors** (`400`, `401`, `404`), wasting capacity on requests that will never succeed.
2. **It retries immediately in a tight loop** with zero backoff and zero jitter, causing synchronized thundering herds.
3. **It has no circuit breaker** during sustained outages, multiplying load on an already struggling downstream service instead of failing fast and letting it recover.

### Acceptance Criteria (Verified by `./learn incident test inc-01`)
Fix `ResilientClient` in `work/incidents/inc-01/client.py` while keeping the constructor and `call(payload)` signature compatible:
- Only retry transient failures (`ServerError` with status `500..599`, `TimeoutError`, `ConnectionError`). Never retry `ClientError` (`400..499`).
- Use **capped exponential backoff with jitter** via `self._sleep(delay)`:
  - Base delay grows exponentially with attempt (`base_delay * (2 ** attempt)`), capped at `max_delay`.
  - Add randomness/jitter using `self._rng` (e.g., full jitter `rng.uniform(0, exp_delay)` or equal jitter `0.5 * exp_delay + rng.uniform(0, 0.5 * exp_delay)`) so concurrent callers desynchronize.
- Implement a **Circuit Breaker**:
  - Track consecutive transient failures (`failure_threshold`).
  - Once `failure_threshold` consecutive transient failures occur, open the circuit and raise `CircuitOpenError` immediately *without* calling `transport` until `recovery_timeout` seconds have elapsed on `self._clock()`.
  - After `recovery_timeout` elapses (half-open probe), allow a call through; if it succeeds, close the circuit and reset failures; if it fails with a transient error, re-open the circuit immediately.

Run the simulation test suite:
```bash
./learn incident test inc-01
```
